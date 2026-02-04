import { NextRequest, NextResponse } from 'next/server';
import { AccessToken } from 'livekit-server-sdk';
import { getSupabaseServerAdminClient } from '@kit/supabase/server-admin-client';
import { createStudiesService } from '~/lib/server/studies/studies.service';
import { WebhookReceiver } from 'livekit-server-sdk';
import { headers } from 'next/headers';
import { reportUsageForUploadedTranscriptsAndVideos } from '~/lib/billing/consumeApi';
import { generatePresignedUrl } from '~/lib/server/azure-upload.service';
import { getLogger } from '@kit/shared/logger';
import { WebhookIdempotencyService } from './idempotency-service';
import { WebhookProcessingContext } from './atomic-processor';

export const maxDuration = 300;

/**
 * Extract study ID and response ID from room name
 * Expected format: "studyId_{studyId}_responseId_{responseId}"
 */
const getStudyIdAndResponseIdFromRoomName = (roomName: string) => {
    const pattern = /^studyId_([^_]+)_responseId_([^_]+)$/;
    const match = roomName.match(pattern);
    if (!match) {
        return {
            studyId: '',
            responseId: '',
        };
    }
    return {
        studyId: match[1] as string,
        responseId: match[2] as string,
    };
};

/**
 * Initialize the webhook idempotency service
 */
const initializeIdempotencyService = () => {
    const supabase = getSupabaseServerAdminClient();
    return new WebhookIdempotencyService(supabase, {
        enableLogging: true,
        logLevel: 'info',
        maxRetries: 3,
        timeoutMs: 60000,
        cleanupAfterDays: 30
    });
};

/**
 * Process LiveKit webhook events with idempotency
 */
const processLiveKitWebhookEvent = async (
    context: WebhookProcessingContext,
    supabase: any
) => {
    const logger = await getLogger();
    const event = context.requestBody;
    const { studyId, responseId } = getStudyIdAndResponseIdFromRoomName(context.relatedRoomName || '');
    
    const ctx = { 
        name: 'transcribe-video.webhook',
        studyId,
        responseId,
        eventType: event.event,
        idempotencyKey: context.idempotencyKey
    };

    logger.info(ctx, 'Processing LiveKit webhook event with idempotency');

    // Handle different event types
    let roomName = '';
    if (event.event === 'egress_ended' || event.event === 'egress_started') {
        roomName = event.egressInfo?.roomName || '';
    } else if (event.event === 'room_finished') {
        roomName = event.room?.name || '';
        // For room_finished events, we just log and return - no recording processing needed
        logger.info({ ...ctx, roomName, eventType: event.event }, 'Room finished event - no recording processing needed');
        return { success: true, message: 'Room finished event processed' };
    } else {
        logger.info({ ...ctx, eventType: event.event }, 'Unhandled event type - ignoring');
        return { success: true, message: 'Event type not processed' };
    }

    if (!roomName) {
        logger.error({ ...ctx, eventType: event.event }, 'No room name found in webhook event');
        throw new Error('No room name found in webhook event');
    }

    const { studyId: parsedStudyId, responseId: parsedResponseId } = getStudyIdAndResponseIdFromRoomName(roomName);

    if (!parsedStudyId || !parsedResponseId) {
        logger.error({ ...ctx, roomName }, 'Invalid room name format');
        throw new Error('Invalid room name format');
    }

    const updateCtx = { ...ctx, studyId: parsedStudyId, responseId: parsedResponseId };
    logger.info(updateCtx, 'Updating participant response with recording info');

    // Update the response with recording metadata
    const { error: updateError } = await supabase.from('studies_participant_responses').update({ 
        video_recording_url: roomName, // Will be updated with actual filename later
        egress_id: event.id,
        transcription_job_started_at: new Date().toISOString(),
        azure_upload_status: event.event === 'egress_ended' ? 'pending' : 'recording'
    }).eq('id', parsedResponseId);

    if (updateError) {
        logger.error({ ...updateCtx, updateError }, 'Failed to update participant response');
        throw new Error(`Database update failed: ${updateError.message}`);
    }

    if (event.event === 'egress_ended') {
        return await processEgressEndedEvent(event, parsedStudyId, parsedResponseId, supabase, logger, updateCtx);
    }

    logger.info(updateCtx, 'Webhook processed successfully');
    return { success: true, message: 'Webhook processed successfully' };
};

/**
 * Process egress ended event
 */
const processEgressEndedEvent = async (
    event: any,
    studyId: string,
    responseId: string,
    supabase: any,
    logger: any,
    ctx: any
) => {
    const egressCtx = { ...ctx, event: 'egress_ended' };
    logger.info(egressCtx, 'Processing egress ended event');

    try {
        // Get study and participant response data
        const study = await createStudiesService(supabase).getStudy(studyId);
        const { data: participantResponse, error: responseError } = await supabase
            .from('studies_participant_responses')
            .select('*')
            .eq('id', responseId)
            .single();

        if (responseError || !participantResponse) {
            logger.error({ ...egressCtx, responseError }, 'Failed to fetch participant response');
            throw new Error('Participant response not found');
        }

        // Check if transcription already exists or is in progress
        const hasExistingTranscription = participantResponse.transcription_job_id || participantResponse.transcript;
        if (hasExistingTranscription) {
            logger.info({ 
                ...egressCtx, 
                hasJobId: !!participantResponse.transcription_job_id, 
                hasTranscript: !!participantResponse.transcript 
            }, 'Skipping Gladia request - transcription already exists or in progress');
            
            // Get recording location from LiveKit egress event to extract filename
            const recordingLocation = event.egressInfo?.fileResults?.[0]?.location;
            if (recordingLocation) {
                const urlParts = recordingLocation.split('/');
                const videoFileName = urlParts[urlParts.length - 1];
                
                // Still update the recording URL but skip Gladia request
                await supabase.from('studies_participant_responses').update({
                    azure_upload_status: 'completed',
                    audio_recording_url: videoFileName,
                    video_recording_url: videoFileName
                }).eq('id', responseId);
                
                logger.info({ ...egressCtx, videoFileName }, 'Updated recording URLs without Gladia transcription');
            } else {
                logger.warn({ ...egressCtx }, 'No recording location found, keeping existing URLs');
            }
            
            return { success: true, message: 'Recording processed, transcription already exists' };
        }

        // Debug: Log the full egress event structure
        logger.info({ 
            ...egressCtx, 
            egressInfo: event.egressInfo,
            fileResults: event.egressInfo?.fileResults,
            streamResults: event.egressInfo?.streamResults 
        }, 'Full egress event structure for debugging');

        // Get recording location from LiveKit egress event
        const recordingLocation = event.egressInfo?.fileResults?.[0]?.location;
        if (!recordingLocation) {
            logger.error({ 
                ...egressCtx,
                egressInfoKeys: event.egressInfo ? Object.keys(event.egressInfo) : null,
                fileResultsLength: event.egressInfo?.fileResults?.length || 0,
                streamResultsLength: event.egressInfo?.streamResults?.length || 0,
                hasEgressInfo: !!event.egressInfo,
                firstFileResult: event.egressInfo?.fileResults?.[0]
            }, 'No recording location found in egress event - debugging info');
            throw new Error('No recording location available');
        }

        logger.info({ ...egressCtx, recordingLocation }, 'Found recording location - file already in Azure!');

        // Extract filename from Azure URL for database tracking
        const urlParts = recordingLocation.split('/');
        const videoFileName = urlParts[urlParts.length - 1];
        
        try {
            // Use our proxy endpoint to serve the Azure blob to Gladia
            const proxyUrl = `https://getconvo.ai/api/azure-proxy/${videoFileName}`;
            let audioUrl = proxyUrl;
            
            logger.info({ 
                ...egressCtx, 
                videoFileName,
                proxyUrl 
            }, 'Using Azure proxy endpoint for Gladia access');

            // Validate Gladia configuration
            const gladiaApiKey = process.env.GLADIA_API_KEY;
            if (!gladiaApiKey) {
                throw new Error('GLADIA_API_KEY environment variable not set');
            }

            const callbackUrl = process.env.GLADIA_CALLBACK_URL;
            if (!callbackUrl) {
                throw new Error('GLADIA_CALLBACK_URL environment variable not set');
            }
            
            // Ensure we're using production domain, not ngrok
            if (callbackUrl.includes('ngrok')) {
                logger.warn({ ...egressCtx, callbackUrl }, 'Using ngrok URL for Gladia callback - should use production domain');
            }

            // Prepare language configuration
            const sourceLanguage = participantResponse.language || 'en';
            const targetLanguage = study.language && study.language !== sourceLanguage ? study.language : null;

            // Prepare Gladia transcription request
            const gladiaRequestBody = {
                // Core configuration
                audio_url: audioUrl,
                callback_url: callbackUrl,
                
                // Callback configuration  
                callback: true,
                callback_config: {
                    url: callbackUrl,
                    method: "POST"
                },
                
                // Language configuration
                language_config: {
                    languages: [sourceLanguage],
                    code_switching: false
                },
                detect_language: true,
                enable_code_switching: false,
                
                // Custom vocabulary configuration
                custom_vocabulary: study.branded_terms?.length > 0,
                ...(study.branded_terms?.length > 0 && {
                    custom_vocabulary_config: {
                        vocabulary: study.branded_terms,
                        default_intensity: 0.6
                    }
                }),
                
                // Speaker diarization
                diarization: true,
                diarization_config: {
                    number_of_speakers: 2,
                    min_speakers: 1,
                    max_speakers: 2,
                    enhanced: false
                },
                diarization_enhanced: false,
                
                // Translation
                translation: targetLanguage !== null,
                ...(targetLanguage && {
                    translation_config: {
                        target_languages: [targetLanguage],
                        model: "enhanced",
                        match_original_utterances: true,
                        context: "",
                        lipsync: true,
                        informal: false,
                        context_adaptation: true
                    }
                }),
                
                // Audio intelligence features
                summarization: false,
                named_entity_recognition: true,
                name_consistency: true,
                sentiment_analysis: true,
                punctuation_enhanced: true,
                
                // Additional features
                sentences: false,
                subtitles: false,
                moderation: false,
                audio_to_llm: false,
                display_mode: false,
                audio_enhancer: true,
                chapterization: false,
                custom_spelling: false,
                speaker_reidentification: false,
                accurate_words_timestamps: false,
                skip_channel_deduplication: false,
                structured_data_extraction: false,
                
                // Custom metadata for tracking
                custom_metadata: {
                    studyId,
                    responseId,
                    videoFileName,
                    idempotencyKey: ctx.idempotencyKey
                }
            };

            const options = {
                method: 'POST',
                headers: { 
                    'x-gladia-key': gladiaApiKey, 
                    'Content-Type': 'application/json' 
                },
                body: JSON.stringify(gladiaRequestBody)
            };

            logger.info({ 
                ...egressCtx, 
                audioUrl: '[REDACTED]',
                requestBody: { 
                    ...gladiaRequestBody, 
                    audio_url: '[REDACTED]' // Don't log the full URL for security
                } 
            }, 'Sending transcription request to Gladia');
            
            const gladiaResponse = await fetch('https://api.gladia.io/v2/pre-recorded', options);
            
            if (gladiaResponse.ok) {
                const responseData = await gladiaResponse.json();
                logger.info({ 
                    ...egressCtx, 
                    responseData 
                }, 'Gladia transcription request successful');
                
                // Update upload status to indicate transcription started
                await supabase.from('studies_participant_responses').update({
                    azure_upload_status: 'completed',
                    azure_upload_last_attempt: new Date().toISOString(),
                    transcription_job_id: responseData.id || null,
                    audio_recording_url: videoFileName,
                    video_recording_url: videoFileName
                }).eq('id', responseId);
                
                return { success: true, message: 'Transcription request sent to Gladia' };
                
            } else {
                const errorText = await gladiaResponse.text();
                logger.error({ 
                    ...egressCtx, 
                    status: gladiaResponse.status, 
                    statusText: gladiaResponse.statusText,
                    error: errorText,
                    headers: Object.fromEntries(gladiaResponse.headers.entries()),
                    requestUrl: 'https://api.gladia.io/v2/pre-recorded',
                    requestHeaders: options.headers
                }, 'Gladia transcription request failed');
                
                // Update status to failed
                await supabase.from('studies_participant_responses').update({
                    azure_upload_status: 'failed',
                    azure_upload_error: `Gladia request failed: ${gladiaResponse.status} ${gladiaResponse.statusText} - ${errorText}`
                }).eq('id', responseId);

                throw new Error(`Gladia request failed: ${gladiaResponse.status} ${gladiaResponse.statusText}`);
            }

        } catch (processError) {
            logger.error({ ...egressCtx, processError }, 'Failed to process Gladia request');
            
            // Even if processing fails, try to update URLs if we have the filename
            const recordingLocation = event.egressInfo?.fileResults?.[0]?.location;
            if (recordingLocation) {
                const urlParts = recordingLocation.split('/');
                const videoFileName = urlParts[urlParts.length - 1];
                
                // Update with filename but mark as failed
                await supabase.from('studies_participant_responses').update({
                    azure_upload_status: 'failed',
                    azure_upload_error: `Recording processing failed: ${processError instanceof Error ? processError.message : 'Unknown error'}`,
                    audio_recording_url: videoFileName,
                    video_recording_url: videoFileName
                }).eq('id', responseId);
                
                logger.info({ ...egressCtx, videoFileName }, 'Updated recording URLs despite processing failure');
            } else {
                // Update status to failed without filename
                await supabase.from('studies_participant_responses').update({
                    azure_upload_status: 'failed',
                    azure_upload_error: `Recording processing failed: ${processError instanceof Error ? processError.message : 'Unknown error'}`
                }).eq('id', responseId);
            }

            throw processError;
        }

    } catch (error) {
        logger.error({ ...egressCtx, error }, 'Error processing egress ended event');
        
        // Even if processing fails, try to update URLs if we have the filename
        const recordingLocation = event.egressInfo?.fileResults?.[0]?.location;
        if (recordingLocation) {
            const urlParts = recordingLocation.split('/');
            const videoFileName = urlParts[urlParts.length - 1];
            
            // Update with filename but mark as failed
            await supabase.from('studies_participant_responses').update({
                azure_upload_status: 'failed',
                azure_upload_error: `Processing error: ${error instanceof Error ? error.message : 'Unknown error'}`,
                audio_recording_url: videoFileName,
                video_recording_url: videoFileName
            }).eq('id', responseId);
            
            logger.info({ ...egressCtx, videoFileName }, 'Updated recording URLs despite processing error');
        } else {
            // Update status to failed without filename
            await supabase.from('studies_participant_responses').update({
                azure_upload_status: 'failed',
                azure_upload_error: `Processing error: ${error instanceof Error ? error.message : 'Unknown error'}`
            }).eq('id', responseId);
        }

        throw error;
    }
};

/**
 * Main POST handler with idempotency support
 */
export async function POST(request: NextRequest) {
    const logger = await getLogger();
    const ctx = { name: 'transcribe-video.webhook' };

    try {
        logger.info(ctx, 'Received LiveKit webhook event');
        
        // Initialize webhook receiver
        const receiver = new WebhookReceiver(
            process.env.LIVEKIT_API_KEY || '',
            process.env.LIVEKIT_API_SECRET || '',
        );

        // Get headers and body
        const headersList = await headers();
        const rawBody = await request.text();
        const signature = headersList.get('authorization') || '';

        // Verify and parse webhook event
        const event = await receiver.receive(rawBody, signature, true);

        logger.info({ ...ctx, eventType: event.event, eventId: event.id }, 'Webhook event received');

        // Initialize idempotency service
        const idempotencyService = initializeIdempotencyService();

        // Convert headers to plain object
        const requestHeaders: Record<string, string> = {};
        headersList.forEach((value, key) => {
            requestHeaders[key] = value;
        });

        // Process webhook with idempotency
        const result = await idempotencyService.processLiveKitWebhook(
            event,
            requestHeaders,
            processLiveKitWebhookEvent
        );

        // Log processing result
        logger.info({ 
            ...ctx, 
            success: result.success,
            status: result.status,
            wasAlreadyProcessed: result.wasAlreadyProcessed,
            processingTimeMs: result.processingTimeMs,
            idempotencyKey: result.idempotencyKey
        }, 'Webhook processing completed');

        // Return appropriate response
        if (result.success) {
            return NextResponse.json({ 
                success: true, 
                message: result.data?.message || 'Webhook processed successfully',
                idempotencyKey: result.idempotencyKey,
                wasAlreadyProcessed: result.wasAlreadyProcessed,
                processingTimeMs: result.processingTimeMs
            });
        } else {
            return NextResponse.json({ 
                success: false, 
                error: result.error || 'Webhook processing failed',
                idempotencyKey: result.idempotencyKey,
                status: result.status
            }, { status: result.status === 'processing' ? 409 : 500 });
        }

    } catch (error) {
        logger.error({ ...ctx, error }, 'Webhook processing failed');
        
        return NextResponse.json({ 
            success: false, 
            error: error instanceof Error ? error.message : 'Failed to process webhook'
        }, { status: 500 });
    }
}

/**
 * Health check endpoint
 */
export async function GET() {
    const idempotencyService = initializeIdempotencyService();
    const stats = await idempotencyService.getProcessingStatistics(1); // Last hour
    
    return NextResponse.json({
        status: 'healthy',
        service: 'transcribe-video-webhook',
        idempotencyEnabled: true,
        stats: {
            totalEvents: stats.totalEvents,
            completedEvents: stats.completedEvents,
            failedEvents: stats.failedEvents,
            processingEvents: stats.processingEvents,
            averageProcessingTimeMs: stats.averageProcessingTimeMs
        }
    });
}