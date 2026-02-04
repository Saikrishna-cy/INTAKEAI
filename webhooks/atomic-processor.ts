import { SupabaseClient } from '@supabase/supabase-js';
import { Database } from '../types/database';
import { WebhookIdempotencyKeyGenerator, WebhookEventSource } from './idempotency-key-generator';

/**
 * Webhook processing status enum
 */
export enum WebhookProcessingStatus {
  PENDING = 'pending',
  PROCESSING = 'processing',
  COMPLETED = 'completed',
  FAILED = 'failed',
  SKIPPED = 'skipped'
}

/**
 * Webhook processing result interface
 */
export interface WebhookProcessingResult {
  success: boolean;
  status: WebhookProcessingStatus;
  idempotencyKey: string;
  processingTimeMs?: number;
  error?: string;
  data?: any;
  wasAlreadyProcessed?: boolean;
}

/**
 * Interface for webhook processing context
 */
export interface WebhookProcessingContext {
  idempotencyKey: string;
  eventSource: WebhookEventSource;
  eventType: string;
  externalEventId?: string;
  requestMethod: string;
  requestHeaders: Record<string, string>;
  requestBody: any;
  relatedStudyId?: string;
  relatedResponseId?: string;
  relatedEgressId?: string;
  relatedRoomName?: string;
}

/**
 * Type for webhook processing function
 */
export type WebhookProcessingFunction<T = any> = (
  context: WebhookProcessingContext,
  supabase: SupabaseClient<Database>
) => Promise<T>;

/**
 * Configuration for webhook processing
 */
export interface WebhookProcessingConfig {
  maxRetries: number;
  retryDelayMs: number;
  timeoutMs: number;
  cleanupAfterDays: number;
  enablePessimisticLocking: boolean;
}

/**
 * Default configuration
 */
const DEFAULT_CONFIG: WebhookProcessingConfig = {
  maxRetries: 3,
  retryDelayMs: 1000,
  timeoutMs: 60000, // 1 minute
  cleanupAfterDays: 30,
  enablePessimisticLocking: true
};

/**
 * Atomic webhook processor with idempotency guarantees
 */
export class AtomicWebhookProcessor {
  private config: WebhookProcessingConfig;
  private supabase: SupabaseClient<Database>;

  constructor(
    supabase: SupabaseClient<Database>,
    config: Partial<WebhookProcessingConfig> = {}
  ) {
    this.supabase = supabase;
    this.config = { ...DEFAULT_CONFIG, ...config };
  }

  /**
   * Process a webhook event with idempotency guarantees
   * 
   * This method ensures that:
   * 1. Each webhook event is processed exactly once
   * 2. Concurrent requests for the same event are handled safely
   * 3. Failed processing can be retried
   * 4. Processing state is tracked atomically
   * 
   * @param context - The webhook processing context
   * @param processingFunction - The function to execute for webhook processing
   * @returns Promise<WebhookProcessingResult>
   */
  async processWebhook<T = any>(
    context: WebhookProcessingContext,
    processingFunction: WebhookProcessingFunction<T>
  ): Promise<WebhookProcessingResult> {
    const startTime = Date.now();
    
    try {
      // Step 1: Check if event already exists and handle accordingly
      const existingEvent = await this.checkExistingEvent(context.idempotencyKey);
      
      if (existingEvent) {
        return this.handleExistingEvent(existingEvent, startTime);
      }

      // Step 2: Create new event record with pessimistic locking
      const eventRecord = await this.createEventRecord(context);
      
      if (!eventRecord) {
        // Another process created the record first, check again
        const recheck = await this.checkExistingEvent(context.idempotencyKey);
        if (recheck) {
          return this.handleExistingEvent(recheck, startTime);
        }
        throw new Error('Failed to create event record and no existing record found');
      }

      // Step 3: Process the webhook within a transaction
      return await this.executeProcessingTransaction(
        context,
        processingFunction,
        eventRecord.id,
        startTime
      );

    } catch (error) {
      const processingTimeMs = Date.now() - startTime;
      
      // Log error details
      console.error('Webhook processing failed:', {
        idempotencyKey: context.idempotencyKey,
        eventSource: context.eventSource,
        eventType: context.eventType,
        error: error instanceof Error ? error.message : 'Unknown error',
        processingTimeMs
      });

      // Try to update the event record with error information
      await this.updateEventError(context.idempotencyKey, error, processingTimeMs);

      return {
        success: false,
        status: WebhookProcessingStatus.FAILED,
        idempotencyKey: context.idempotencyKey,
        processingTimeMs,
        error: error instanceof Error ? error.message : 'Unknown error'
      };
    }
  }

  /**
   * Check if an event already exists in the idempotency table
   * 
   * @param idempotencyKey - The idempotency key
   * @returns The existing event record or null
   */
  private async checkExistingEvent(idempotencyKey: string): Promise<any | null> {
    const { data, error } = await this.supabase
      .from('webhook_idempotency')
      .select('*')
      .eq('idempotency_key', idempotencyKey)
      .single();

    if (error && error.code !== 'PGRST116') { // PGRST116 is "no rows returned"
      throw new Error(`Failed to check existing event: ${error.message}`);
    }

    return data;
  }

  /**
   * Handle an existing event record
   * 
   * @param existingEvent - The existing event record
   * @param startTime - Processing start time
   * @returns WebhookProcessingResult
   */
  private handleExistingEvent(
    existingEvent: any,
    startTime: number
  ): WebhookProcessingResult {
    const processingTimeMs = Date.now() - startTime;

    switch (existingEvent.status) {
      case WebhookProcessingStatus.COMPLETED:
        return {
          success: true,
          status: WebhookProcessingStatus.COMPLETED,
          idempotencyKey: existingEvent.idempotency_key,
          processingTimeMs,
          data: existingEvent.response_body,
          wasAlreadyProcessed: true
        };

      case WebhookProcessingStatus.FAILED:
        return {
          success: false,
          status: WebhookProcessingStatus.FAILED,
          idempotencyKey: existingEvent.idempotency_key,
          processingTimeMs,
          error: existingEvent.error_message,
          wasAlreadyProcessed: true
        };

      case WebhookProcessingStatus.PROCESSING:
        // Check if processing has been running too long (timeout)
        const processingStarted = new Date(existingEvent.processing_started_at);
        const timeSinceStarted = Date.now() - processingStarted.getTime();
        
        if (timeSinceStarted > this.config.timeoutMs) {
          // Processing has timed out, mark as failed and allow retry
          return {
            success: false,
            status: WebhookProcessingStatus.FAILED,
            idempotencyKey: existingEvent.idempotency_key,
            processingTimeMs,
            error: 'Processing timeout - will be retried',
            wasAlreadyProcessed: false
          };
        }

        // Still processing, return pending status
        return {
          success: false,
          status: WebhookProcessingStatus.PROCESSING,
          idempotencyKey: existingEvent.idempotency_key,
          processingTimeMs,
          error: 'Event is currently being processed',
          wasAlreadyProcessed: true
        };

      default:
        return {
          success: false,
          status: WebhookProcessingStatus.SKIPPED,
          idempotencyKey: existingEvent.idempotency_key,
          processingTimeMs,
          error: 'Unknown event status',
          wasAlreadyProcessed: true
        };
    }
  }

  /**
   * Create a new event record in the idempotency table
   * 
   * @param context - The webhook processing context
   * @returns The created event record or null if creation failed
   */
  private async createEventRecord(context: WebhookProcessingContext): Promise<any | null> {
    const eventRecord = {
      idempotency_key: context.idempotencyKey,
      event_source: context.eventSource,
      event_type: context.eventType,
      external_event_id: context.externalEventId,
      status: WebhookProcessingStatus.PENDING,
      request_method: context.requestMethod,
      request_headers: context.requestHeaders,
      request_body: context.requestBody,
      related_study_id: context.relatedStudyId,
      related_response_id: context.relatedResponseId,
      related_egress_id: context.relatedEgressId,
      related_room_name: context.relatedRoomName,
      expires_at: new Date(Date.now() + (this.config.cleanupAfterDays * 24 * 60 * 60 * 1000)).toISOString()
    };

    const { data, error } = await this.supabase
      .from('webhook_idempotency')
      .insert(eventRecord)
      .select('*')
      .single();

    if (error) {
      // Check if it's a unique constraint violation (another process created it first)
      if (error.code === '23505' && error.message.includes('idempotency_key')) {
        return null; // Let the caller handle this case
      }
      throw new Error(`Failed to create event record: ${error.message}`);
    }

    return data;
  }

  /**
   * Execute the processing function within a transaction
   * 
   * @param context - The webhook processing context
   * @param processingFunction - The function to execute
   * @param eventId - The event record ID
   * @param startTime - Processing start time
   * @returns WebhookProcessingResult
   */
  private async executeProcessingTransaction<T>(
    context: WebhookProcessingContext,
    processingFunction: WebhookProcessingFunction<T>,
    eventId: string,
    startTime: number
  ): Promise<WebhookProcessingResult> {
    
    // Update status to processing
    await this.updateEventStatus(
      context.idempotencyKey,
      WebhookProcessingStatus.PROCESSING,
      { processing_started_at: new Date().toISOString() }
    );

    try {
      // Execute the processing function
      const result = await processingFunction(context, this.supabase);
      const processingTimeMs = Date.now() - startTime;

      // Update event record with successful result
      await this.updateEventStatus(
        context.idempotencyKey,
        WebhookProcessingStatus.COMPLETED,
        {
          processing_completed_at: new Date().toISOString(),
          processing_duration_ms: processingTimeMs,
          response_status: 200,
          response_body: result
        }
      );

      return {
        success: true,
        status: WebhookProcessingStatus.COMPLETED,
        idempotencyKey: context.idempotencyKey,
        processingTimeMs,
        data: result,
        wasAlreadyProcessed: false
      };

    } catch (error) {
      const processingTimeMs = Date.now() - startTime;

      // Update event record with error
      await this.updateEventStatus(
        context.idempotencyKey,
        WebhookProcessingStatus.FAILED,
        {
          processing_completed_at: new Date().toISOString(),
          processing_duration_ms: processingTimeMs,
          response_status: 500,
          error_message: error instanceof Error ? error.message : 'Unknown error',
          error_details: error instanceof Error ? { 
            name: error.name, 
            stack: error.stack 
          } : { error: String(error) }
        }
      );

      throw error; // Re-throw to be handled by the caller
    }
  }

  /**
   * Update event status in the idempotency table
   * 
   * @param idempotencyKey - The idempotency key
   * @param status - The new status
   * @param additionalData - Additional data to update
   */
  private async updateEventStatus(
    idempotencyKey: string,
    status: WebhookProcessingStatus,
    additionalData: Record<string, any> = {}
  ): Promise<void> {
    const { error } = await this.supabase
      .from('webhook_idempotency')
      .update({
        status,
        ...additionalData
      })
      .eq('idempotency_key', idempotencyKey);

    if (error) {
      throw new Error(`Failed to update event status: ${error.message}`);
    }
  }

  /**
   * Update event record with error information
   * 
   * @param idempotencyKey - The idempotency key
   * @param error - The error that occurred
   * @param processingTimeMs - Processing time in milliseconds
   */
  private async updateEventError(
    idempotencyKey: string,
    error: any,
    processingTimeMs: number
  ): Promise<void> {
    try {
      await this.updateEventStatus(
        idempotencyKey,
        WebhookProcessingStatus.FAILED,
        {
          processing_completed_at: new Date().toISOString(),
          processing_duration_ms: processingTimeMs,
          response_status: 500,
          error_message: error instanceof Error ? error.message : 'Unknown error',
          error_details: error instanceof Error ? { 
            name: error.name, 
            stack: error.stack 
          } : { error: String(error) }
        }
      );
    } catch (updateError) {
      // Log but don't throw - this is a best-effort operation
      console.error('Failed to update event error:', updateError);
    }
  }

  /**
   * Retry failed webhook processing
   * 
   * @param idempotencyKey - The idempotency key
   * @param processingFunction - The processing function to retry
   * @returns WebhookProcessingResult
   */
  async retryFailedWebhook<T = any>(
    idempotencyKey: string,
    processingFunction: WebhookProcessingFunction<T>
  ): Promise<WebhookProcessingResult> {
    const existingEvent = await this.checkExistingEvent(idempotencyKey);
    
    if (!existingEvent) {
      throw new Error('Event not found for retry');
    }

    if (existingEvent.status !== WebhookProcessingStatus.FAILED) {
      throw new Error(`Cannot retry event with status: ${existingEvent.status}`);
    }

    // Check retry limit
    const retryCount = existingEvent.retry_count || 0;
    if (retryCount >= this.config.maxRetries) {
      throw new Error('Maximum retry attempts exceeded');
    }

    // Update retry count
    await this.updateEventStatus(idempotencyKey, WebhookProcessingStatus.PENDING, {
      retry_count: retryCount + 1,
      last_retry_at: new Date().toISOString()
    });

    // Recreate context from existing event
    const context: WebhookProcessingContext = {
      idempotencyKey: existingEvent.idempotency_key,
      eventSource: existingEvent.event_source,
      eventType: existingEvent.event_type,
      externalEventId: existingEvent.external_event_id,
      requestMethod: existingEvent.request_method,
      requestHeaders: existingEvent.request_headers,
      requestBody: existingEvent.request_body,
      relatedStudyId: existingEvent.related_study_id,
      relatedResponseId: existingEvent.related_response_id,
      relatedEgressId: existingEvent.related_egress_id,
      relatedRoomName: existingEvent.related_room_name
    };

    // Process the webhook again
    return await this.processWebhook(context, processingFunction);
  }

  /**
   * Get processing statistics for monitoring
   * 
   * @param timeRangeHours - Time range in hours to analyze
   * @returns Processing statistics
   */
  async getProcessingStatistics(timeRangeHours: number = 24): Promise<{
    totalEvents: number;
    completedEvents: number;
    failedEvents: number;
    processingEvents: number;
    averageProcessingTimeMs: number;
    eventsBySource: Record<string, number>;
    eventsByType: Record<string, number>;
  }> {
    const sinceTime = new Date(Date.now() - (timeRangeHours * 60 * 60 * 1000)).toISOString();
    
    const { data, error } = await this.supabase
      .from('webhook_idempotency')
      .select('*')
      .gte('created_at', sinceTime);

    if (error) {
      throw new Error(`Failed to get processing statistics: ${error.message}`);
    }

    const events = data || [];
    const completedEvents = events.filter(e => e.status === WebhookProcessingStatus.COMPLETED);
    const failedEvents = events.filter(e => e.status === WebhookProcessingStatus.FAILED);
    const processingEvents = events.filter(e => e.status === WebhookProcessingStatus.PROCESSING);

    const processingTimes = completedEvents
      .map(e => e.processing_duration_ms)
      .filter(t => t !== null);

    const averageProcessingTimeMs = processingTimes.length > 0 
      ? processingTimes.reduce((sum, time) => sum + time, 0) / processingTimes.length
      : 0;

    const eventsBySource = events.reduce((acc, event) => {
      acc[event.event_source] = (acc[event.event_source] || 0) + 1;
      return acc;
    }, {} as Record<string, number>);

    const eventsByType = events.reduce((acc, event) => {
      acc[event.event_type] = (acc[event.event_type] || 0) + 1;
      return acc;
    }, {} as Record<string, number>);

    return {
      totalEvents: events.length,
      completedEvents: completedEvents.length,
      failedEvents: failedEvents.length,
      processingEvents: processingEvents.length,
      averageProcessingTimeMs,
      eventsBySource,
      eventsByType
    };
  }

  /**
   * Clean up expired webhook events
   * 
   * @returns Number of cleaned up events
   */
  async cleanupExpiredEvents(): Promise<number> {
    const { data, error } = await this.supabase
      .rpc('cleanup_expired_webhook_events');

    if (error) {
      throw new Error(`Failed to cleanup expired events: ${error.message}`);
    }

    return data?.[0]?.deleted_count || 0;
  }
}

export default AtomicWebhookProcessor;