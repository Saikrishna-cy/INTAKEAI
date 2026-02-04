/**
 * Example usage of the Webhook Idempotency System
 * 
 * This file demonstrates how to integrate and use the webhook idempotency system
 * in your application.
 */

import { NextRequest, NextResponse } from 'next/server';
import { WebhookReceiver } from 'livekit-server-sdk';
import { getSupabaseServerAdminClient } from '@kit/supabase/server-admin-client';
import { WebhookIdempotencyService } from './idempotency-service';
import { WebhookCleanupManager } from './cleanup-strategy';
import { WebhookProcessingContext } from './atomic-processor';

/**
 * Example 1: Basic LiveKit webhook processing with idempotency
 */
export async function processLiveKitWebhookWithIdempotency(request: NextRequest) {
  try {
    // Initialize webhook receiver
    const receiver = new WebhookReceiver(
      process.env.LIVEKIT_API_KEY!,
      process.env.LIVEKIT_API_SECRET!
    );

    // Parse webhook event
    const rawBody = await request.text();
    const signature = request.headers.get('authorization') || '';
    const event = await receiver.receive(rawBody, signature, true);

    // Initialize idempotency service
    const supabase = getSupabaseServerAdminClient();
    const idempotencyService = new WebhookIdempotencyService(supabase, {
      enableLogging: true,
      logLevel: 'info',
      maxRetries: 3
    });

    // Convert headers to plain object
    const requestHeaders: Record<string, string> = {};
    request.headers.forEach((value, key) => {
      requestHeaders[key] = value;
    });

    // Process webhook with idempotency
    const result = await idempotencyService.processLiveKitWebhook(
      event,
      requestHeaders,
      async (context: WebhookProcessingContext, supabase) => {
        // Your actual webhook processing logic here
        return await handleLiveKitEvent(context, supabase);
      }
    );

    // Return appropriate response
    if (result.success) {
      return NextResponse.json({
        success: true,
        message: 'Webhook processed successfully',
        idempotencyKey: result.idempotencyKey,
        wasAlreadyProcessed: result.wasAlreadyProcessed,
        processingTimeMs: result.processingTimeMs
      });
    } else {
      return NextResponse.json({
        success: false,
        error: result.error,
        idempotencyKey: result.idempotencyKey,
        status: result.status
      }, { status: result.status === 'processing' ? 409 : 500 });
    }

  } catch (error) {
    console.error('Webhook processing failed:', error);
    return NextResponse.json({
      success: false,
      error: 'Internal server error'
    }, { status: 500 });
  }
}

/**
 * Example 2: Gladia webhook processing with idempotency
 */
export async function processGladiaWebhookWithIdempotency(request: NextRequest) {
  try {
    // Parse Gladia webhook event
    const gladiaEvent = await request.json();

    // Initialize idempotency service
    const supabase = getSupabaseServerAdminClient();
    const idempotencyService = new WebhookIdempotencyService(supabase);

    // Convert headers to plain object
    const requestHeaders: Record<string, string> = {};
    request.headers.forEach((value, key) => {
      requestHeaders[key] = value;
    });

    // Process webhook with idempotency
    const result = await idempotencyService.processGladiaWebhook(
      gladiaEvent,
      requestHeaders,
      async (context: WebhookProcessingContext, supabase) => {
        return await handleGladiaEvent(context, supabase);
      }
    );

    return NextResponse.json({
      success: result.success,
      message: result.success ? 'Webhook processed' : result.error,
      idempotencyKey: result.idempotencyKey
    });

  } catch (error) {
    console.error('Gladia webhook processing failed:', error);
    return NextResponse.json({
      success: false,
      error: 'Internal server error'
    }, { status: 500 });
  }
}

/**
 * Example 3: Generic webhook processing
 */
export async function processGenericWebhookWithIdempotency(
  source: string,
  eventType: string,
  eventId: string,
  requestBody: any,
  requestHeaders: Record<string, string>
) {
  const supabase = getSupabaseServerAdminClient();
  const idempotencyService = new WebhookIdempotencyService(supabase);

  const result = await idempotencyService.processGenericWebhook(
    source as any,
    eventType,
    eventId,
    requestBody,
    requestHeaders,
    async (context: WebhookProcessingContext, supabase) => {
      return await handleGenericEvent(context, supabase);
    }
  );

  return result;
}

/**
 * Example 4: Retry failed webhook
 */
export async function retryFailedWebhook(idempotencyKey: string) {
  const supabase = getSupabaseServerAdminClient();
  const idempotencyService = new WebhookIdempotencyService(supabase);

  const result = await idempotencyService.retryFailedWebhook(
    idempotencyKey,
    async (context: WebhookProcessingContext, supabase) => {
      // Determine the processing function based on event source
      switch (context.eventSource) {
        case 'livekit':
          return await handleLiveKitEvent(context, supabase);
        case 'gladia':
          return await handleGladiaEvent(context, supabase);
        default:
          return await handleGenericEvent(context, supabase);
      }
    }
  );

  return result;
}

/**
 * Example 5: Setup automated cleanup
 */
export function setupWebhookCleanup() {
  const supabase = getSupabaseServerAdminClient();
  const cleanupManager = new WebhookCleanupManager(supabase, {
    completedEventRetentionDays: 30,
    failedEventRetentionDays: 7,
    enableLogging: true,
    cleanupIntervalMs: 24 * 60 * 60 * 1000, // 24 hours
    batchSize: 100,
    maxEventsPerRun: 1000,
    preserveForStudyIds: [], // Add study IDs to preserve
    aggressiveCleanupEventTypes: ['room_finished', 'participant_left'],
    aggressiveCleanupRetentionDays: 1
  });

  // Start automated cleanup
  cleanupManager.start();

  // Optionally, expose cleanup management endpoints
  return {
    runCleanup: () => cleanupManager.runCleanup(),
    getCleanupStats: () => cleanupManager.getCleanupStats(),
    getHealthMetrics: () => cleanupManager.getHealthMetrics(),
    stop: () => cleanupManager.stop()
  };
}

/**
 * Example 6: Health check endpoint
 */
export async function webhookHealthCheck() {
  const supabase = getSupabaseServerAdminClient();
  const idempotencyService = new WebhookIdempotencyService(supabase);
  
  // Get processing statistics for the last 24 hours
  const stats = await idempotencyService.getProcessingStatistics(24);
  
  // Get current metrics
  const metrics = idempotencyService.getCurrentMetrics();
  
  const isHealthy = 
    stats.failedEvents < stats.totalEvents * 0.1 && // Less than 10% failure rate
    stats.processingEvents < 10; // Less than 10 events currently processing

  return {
    status: isHealthy ? 'healthy' : 'unhealthy',
    service: 'webhook-idempotency',
    timestamp: new Date().toISOString(),
    statistics: {
      last24Hours: stats,
      currentMetrics: metrics
    }
  };
}

/**
 * Example 7: Monitoring dashboard data
 */
export async function getWebhookMonitoringData() {
  const supabase = getSupabaseServerAdminClient();
  const idempotencyService = new WebhookIdempotencyService(supabase);
  const cleanupManager = new WebhookCleanupManager(supabase);

  const [
    hourlyStats,
    dailyStats,
    weeklyStats,
    cleanupStats,
    healthMetrics
  ] = await Promise.all([
    idempotencyService.getProcessingStatistics(1),
    idempotencyService.getProcessingStatistics(24),
    idempotencyService.getProcessingStatistics(24 * 7),
    cleanupManager.getCleanupStats(),
    cleanupManager.getHealthMetrics()
  ]);

  return {
    timeRanges: {
      lastHour: hourlyStats,
      lastDay: dailyStats,
      lastWeek: weeklyStats
    },
    cleanup: cleanupStats,
    health: healthMetrics,
    currentMetrics: idempotencyService.getCurrentMetrics()
  };
}

/**
 * Example webhook processing functions
 */

// LiveKit event handler
async function handleLiveKitEvent(
  context: WebhookProcessingContext,
  supabase: any
): Promise<any> {
  const event = context.requestBody;
  
  console.log('Processing LiveKit event:', {
    eventType: event.event,
    eventId: event.id,
    roomName: context.relatedRoomName,
    studyId: context.relatedStudyId,
    responseId: context.relatedResponseId
  });

  // Your actual LiveKit processing logic here
  // This is where you would handle egress_ended, egress_started, etc.
  
  switch (event.event) {
    case 'egress_ended':
      return await handleEgressEnded(event, context, supabase);
    case 'egress_started':
      return await handleEgressStarted(event, context, supabase);
    case 'room_finished':
      return await handleRoomFinished(event, context, supabase);
    default:
      return { success: true, message: 'Event type not handled' };
  }
}

// Gladia event handler
async function handleGladiaEvent(
  context: WebhookProcessingContext,
  supabase: any
): Promise<any> {
  const event = context.requestBody;
  
  console.log('Processing Gladia event:', {
    eventId: event.id,
    status: event.status,
    studyId: context.relatedStudyId,
    responseId: context.relatedResponseId
  });

  // Your actual Gladia processing logic here
  // This is where you would handle transcription completion, etc.
  
  if (event.status === 'done') {
    return await handleTranscriptionComplete(event, context, supabase);
  } else if (event.status === 'error') {
    return await handleTranscriptionError(event, context, supabase);
  }

  return { success: true, message: 'Gladia event processed' };
}

// Generic event handler
async function handleGenericEvent(
  context: WebhookProcessingContext,
  supabase: any
): Promise<any> {
  console.log('Processing generic event:', {
    source: context.eventSource,
    eventType: context.eventType,
    eventId: context.externalEventId
  });

  // Your generic processing logic here
  return { success: true, message: 'Generic event processed' };
}

// Specific event handlers (implement these based on your business logic)
async function handleEgressEnded(event: any, context: WebhookProcessingContext, supabase: any) {
  // Handle egress ended logic
  return { success: true, message: 'Egress ended processed' };
}

async function handleEgressStarted(event: any, context: WebhookProcessingContext, supabase: any) {
  // Handle egress started logic
  return { success: true, message: 'Egress started processed' };
}

async function handleRoomFinished(event: any, context: WebhookProcessingContext, supabase: any) {
  // Handle room finished logic
  return { success: true, message: 'Room finished processed' };
}

async function handleTranscriptionComplete(event: any, context: WebhookProcessingContext, supabase: any) {
  // Handle transcription completion
  return { success: true, message: 'Transcription completed' };
}

async function handleTranscriptionError(event: any, context: WebhookProcessingContext, supabase: any) {
  // Handle transcription error
  return { success: true, message: 'Transcription error handled' };
}

/**
 * Example 8: Testing utilities
 */
export class WebhookIdempotencyTestUtils {
  static async testIdempotency(
    eventProcessor: (event: any, headers: Record<string, string>) => Promise<any>,
    testEvent: any,
    testHeaders: Record<string, string>
  ) {
    // Process the same event twice
    const result1 = await eventProcessor(testEvent, testHeaders);
    const result2 = await eventProcessor(testEvent, testHeaders);

    // Verify idempotency
    console.log('First processing:', result1);
    console.log('Second processing:', result2);
    
    if (result2.wasAlreadyProcessed) {
      console.log('✅ Idempotency working correctly');
    } else {
      console.error('❌ Idempotency failed - event processed twice');
    }

    return {
      firstResult: result1,
      secondResult: result2,
      isIdempotent: result2.wasAlreadyProcessed
    };
  }

  static async testConcurrency(
    eventProcessor: (event: any, headers: Record<string, string>) => Promise<any>,
    testEvent: any,
    testHeaders: Record<string, string>,
    concurrentRequests: number = 5
  ) {
    // Process the same event concurrently
    const promises = Array(concurrentRequests).fill(null).map(() => 
      eventProcessor(testEvent, testHeaders)
    );

    const results = await Promise.allSettled(promises);
    
    const successfulResults = results
      .filter(r => r.status === 'fulfilled')
      .map(r => (r as PromiseFulfilledResult<any>).value);

    const processedOnce = successfulResults.filter(r => !r.wasAlreadyProcessed).length;
    const duplicates = successfulResults.filter(r => r.wasAlreadyProcessed).length;

    console.log(`Concurrent processing test:
      - Successful requests: ${successfulResults.length}
      - Processed once: ${processedOnce}
      - Duplicates detected: ${duplicates}
    `);

    return {
      totalRequests: concurrentRequests,
      successfulRequests: successfulResults.length,
      processedOnce,
      duplicatesDetected: duplicates,
      isConcurrencySafe: processedOnce === 1
    };
  }
}

export default {
  processLiveKitWebhookWithIdempotency,
  processGladiaWebhookWithIdempotency,
  processGenericWebhookWithIdempotency,
  retryFailedWebhook,
  setupWebhookCleanup,
  webhookHealthCheck,
  getWebhookMonitoringData,
  WebhookIdempotencyTestUtils
};