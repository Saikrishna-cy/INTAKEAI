import { SupabaseClient } from '@supabase/supabase-js';
import { Database } from '../types/database';
import { 
  WebhookIdempotencyKeyGenerator, 
  WebhookEventSource, 
  LiveKitWebhookEvent,
  GladiaWebhookEvent
} from './idempotency-key-generator';
import { 
  AtomicWebhookProcessor, 
  WebhookProcessingContext, 
  WebhookProcessingResult, 
  WebhookProcessingFunction,
  WebhookProcessingConfig
} from './atomic-processor';

/**
 * Configuration for the webhook idempotency service
 */
export interface WebhookIdempotencyServiceConfig extends WebhookProcessingConfig {
  enableMetrics: boolean;
  enableLogging: boolean;
  logLevel: 'debug' | 'info' | 'warn' | 'error';
  metricsCollectionInterval: number;
}

/**
 * Default service configuration
 */
const DEFAULT_SERVICE_CONFIG: WebhookIdempotencyServiceConfig = {
  maxRetries: 3,
  retryDelayMs: 1000,
  timeoutMs: 60000,
  cleanupAfterDays: 30,
  enablePessimisticLocking: true,
  enableMetrics: true,
  enableLogging: true,
  logLevel: 'info',
  metricsCollectionInterval: 60000 // 1 minute
};

/**
 * Webhook processing metrics
 */
export interface WebhookProcessingMetrics {
  totalProcessed: number;
  totalSuccess: number;
  totalFailure: number;
  totalDuplicate: number;
  averageProcessingTime: number;
  processingTimePercentiles: {
    p50: number;
    p95: number;
    p99: number;
  };
  eventsBySource: Record<string, number>;
  eventsByType: Record<string, number>;
  errorsByType: Record<string, number>;
}

/**
 * Logger interface
 */
export interface WebhookLogger {
  debug(message: string, data?: any): void;
  info(message: string, data?: any): void;
  warn(message: string, data?: any): void;
  error(message: string, data?: any): void;
}

/**
 * Default console logger implementation
 */
export class ConsoleWebhookLogger implements WebhookLogger {
  private logLevel: string;

  constructor(logLevel: string = 'info') {
    this.logLevel = logLevel;
  }

  private shouldLog(level: string): boolean {
    const levels = ['debug', 'info', 'warn', 'error'];
    return levels.indexOf(level) >= levels.indexOf(this.logLevel);
  }

  debug(message: string, data?: any): void {
    if (this.shouldLog('debug')) {
      console.debug(`[WEBHOOK-DEBUG] ${message}`, data ? JSON.stringify(data, null, 2) : '');
    }
  }

  info(message: string, data?: any): void {
    if (this.shouldLog('info')) {
      console.info(`[WEBHOOK-INFO] ${message}`, data ? JSON.stringify(data, null, 2) : '');
    }
  }

  warn(message: string, data?: any): void {
    if (this.shouldLog('warn')) {
      console.warn(`[WEBHOOK-WARN] ${message}`, data ? JSON.stringify(data, null, 2) : '');
    }
  }

  error(message: string, data?: any): void {
    if (this.shouldLog('error')) {
      console.error(`[WEBHOOK-ERROR] ${message}`, data ? JSON.stringify(data, null, 2) : '');
    }
  }
}

/**
 * Comprehensive webhook idempotency service
 */
export class WebhookIdempotencyService {
  private supabase: SupabaseClient<Database>;
  private processor: AtomicWebhookProcessor;
  private config: WebhookIdempotencyServiceConfig;
  private logger: WebhookLogger;
  private metrics: WebhookProcessingMetrics;
  private metricsInterval?: NodeJS.Timeout;

  constructor(
    supabase: SupabaseClient<Database>,
    config: Partial<WebhookIdempotencyServiceConfig> = {},
    logger?: WebhookLogger
  ) {
    this.supabase = supabase;
    this.config = { ...DEFAULT_SERVICE_CONFIG, ...config };
    this.logger = logger || new ConsoleWebhookLogger(this.config.logLevel);
    this.processor = new AtomicWebhookProcessor(supabase, this.config);
    
    this.metrics = {
      totalProcessed: 0,
      totalSuccess: 0,
      totalFailure: 0,
      totalDuplicate: 0,
      averageProcessingTime: 0,
      processingTimePercentiles: { p50: 0, p95: 0, p99: 0 },
      eventsBySource: {},
      eventsByType: {},
      errorsByType: {}
    };

    if (this.config.enableMetrics) {
      this.startMetricsCollection();
    }
  }

  /**
   * Process a LiveKit webhook event with idempotency guarantees
   * 
   * @param event - The LiveKit webhook event
   * @param requestHeaders - HTTP request headers
   * @param processingFunction - The function to process the event
   * @returns WebhookProcessingResult
   */
  async processLiveKitWebhook<T = any>(
    event: LiveKitWebhookEvent,
    requestHeaders: Record<string, string>,
    processingFunction: WebhookProcessingFunction<T>
  ): Promise<WebhookProcessingResult> {
    const startTime = Date.now();
    
    try {
      // Generate idempotency key
      const idempotencyKey = WebhookIdempotencyKeyGenerator.generateLiveKitKey(event);
      
      // Parse room name for related entities
      const roomName = event.room?.name || event.egressInfo?.roomName || '';
      const { studyId, responseId } = this.parseRoomName(roomName);
      
      // Create processing context
      const context: WebhookProcessingContext = {
        idempotencyKey,
        eventSource: WebhookEventSource.LIVEKIT,
        eventType: event.event,
        externalEventId: event.id,
        requestMethod: 'POST',
        requestHeaders,
        requestBody: event,
        relatedStudyId: studyId,
        relatedResponseId: responseId,
        relatedEgressId: event.egressInfo?.egressId,
        relatedRoomName: roomName
      };

      this.logger.debug('Processing LiveKit webhook event', {
        idempotencyKey,
        eventType: event.event,
        eventId: event.id,
        roomName,
        studyId,
        responseId
      });

      // Process the webhook
      const result = await this.processor.processWebhook(context, processingFunction);
      
      // Update metrics
      this.updateMetrics(result, startTime);
      
      this.logger.info('LiveKit webhook processed', {
        idempotencyKey,
        success: result.success,
        status: result.status,
        wasAlreadyProcessed: result.wasAlreadyProcessed,
        processingTimeMs: result.processingTimeMs
      });

      return result;

    } catch (error) {
      const processingTimeMs = Date.now() - startTime;
      
      this.logger.error('LiveKit webhook processing failed', {
        eventId: event.id,
        eventType: event.event,
        error: error instanceof Error ? error.message : 'Unknown error',
        processingTimeMs
      });

      // Update error metrics
      this.updateErrorMetrics(error, WebhookEventSource.LIVEKIT, event.event);

      throw error;
    }
  }

  /**
   * Process a Gladia webhook event with idempotency guarantees
   * 
   * @param event - The Gladia webhook event
   * @param requestHeaders - HTTP request headers
   * @param processingFunction - The function to process the event
   * @returns WebhookProcessingResult
   */
  async processGladiaWebhook<T = any>(
    event: GladiaWebhookEvent,
    requestHeaders: Record<string, string>,
    processingFunction: WebhookProcessingFunction<T>
  ): Promise<WebhookProcessingResult> {
    const startTime = Date.now();
    
    try {
      // Generate idempotency key
      const idempotencyKey = WebhookIdempotencyKeyGenerator.generateGladiaKey(event);
      
      // Create processing context
      const context: WebhookProcessingContext = {
        idempotencyKey,
        eventSource: WebhookEventSource.GLADIA,
        eventType: `transcription_${event.status}`,
        externalEventId: event.id,
        requestMethod: 'POST',
        requestHeaders,
        requestBody: event,
        relatedStudyId: event.custom_metadata?.studyId,
        relatedResponseId: event.custom_metadata?.responseId
      };

      this.logger.debug('Processing Gladia webhook event', {
        idempotencyKey,
        eventType: context.eventType,
        eventId: event.id,
        status: event.status,
        studyId: event.custom_metadata?.studyId,
        responseId: event.custom_metadata?.responseId
      });

      // Process the webhook
      const result = await this.processor.processWebhook(context, processingFunction);
      
      // Update metrics
      this.updateMetrics(result, startTime);
      
      this.logger.info('Gladia webhook processed', {
        idempotencyKey,
        success: result.success,
        status: result.status,
        wasAlreadyProcessed: result.wasAlreadyProcessed,
        processingTimeMs: result.processingTimeMs
      });

      return result;

    } catch (error) {
      const processingTimeMs = Date.now() - startTime;
      
      this.logger.error('Gladia webhook processing failed', {
        eventId: event.id,
        status: event.status,
        error: error instanceof Error ? error.message : 'Unknown error',
        processingTimeMs
      });

      // Update error metrics
      this.updateErrorMetrics(error, WebhookEventSource.GLADIA, `transcription_${event.status}`);

      throw error;
    }
  }

  /**
   * Process a generic webhook event with idempotency guarantees
   * 
   * @param source - The webhook source
   * @param eventType - The event type
   * @param eventId - The event ID
   * @param requestBody - The request body
   * @param requestHeaders - HTTP request headers
   * @param processingFunction - The function to process the event
   * @param additionalData - Additional data for key generation
   * @returns WebhookProcessingResult
   */
  async processGenericWebhook<T = any>(
    source: WebhookEventSource,
    eventType: string,
    eventId: string,
    requestBody: any,
    requestHeaders: Record<string, string>,
    processingFunction: WebhookProcessingFunction<T>,
    additionalData?: Record<string, any>
  ): Promise<WebhookProcessingResult> {
    const startTime = Date.now();
    
    try {
      // Generate idempotency key
      const idempotencyKey = WebhookIdempotencyKeyGenerator.generateGenericKey(
        source,
        eventType,
        eventId,
        additionalData
      );
      
      // Create processing context
      const context: WebhookProcessingContext = {
        idempotencyKey,
        eventSource: source,
        eventType,
        externalEventId: eventId,
        requestMethod: 'POST',
        requestHeaders,
        requestBody,
        relatedStudyId: additionalData?.studyId,
        relatedResponseId: additionalData?.responseId,
        relatedEgressId: additionalData?.egressId,
        relatedRoomName: additionalData?.roomName
      };

      this.logger.debug('Processing generic webhook event', {
        idempotencyKey,
        source,
        eventType,
        eventId
      });

      // Process the webhook
      const result = await this.processor.processWebhook(context, processingFunction);
      
      // Update metrics
      this.updateMetrics(result, startTime);
      
      this.logger.info('Generic webhook processed', {
        idempotencyKey,
        success: result.success,
        status: result.status,
        wasAlreadyProcessed: result.wasAlreadyProcessed,
        processingTimeMs: result.processingTimeMs
      });

      return result;

    } catch (error) {
      const processingTimeMs = Date.now() - startTime;
      
      this.logger.error('Generic webhook processing failed', {
        source,
        eventType,
        eventId,
        error: error instanceof Error ? error.message : 'Unknown error',
        processingTimeMs
      });

      // Update error metrics
      this.updateErrorMetrics(error, source, eventType);

      throw error;
    }
  }

  /**
   * Retry a failed webhook event
   * 
   * @param idempotencyKey - The idempotency key
   * @param processingFunction - The processing function
   * @returns WebhookProcessingResult
   */
  async retryFailedWebhook<T = any>(
    idempotencyKey: string,
    processingFunction: WebhookProcessingFunction<T>
  ): Promise<WebhookProcessingResult> {
    const startTime = Date.now();
    
    try {
      this.logger.info('Retrying failed webhook', { idempotencyKey });

      const result = await this.processor.retryFailedWebhook(idempotencyKey, processingFunction);
      
      // Update metrics
      this.updateMetrics(result, startTime);
      
      this.logger.info('Webhook retry completed', {
        idempotencyKey,
        success: result.success,
        status: result.status,
        processingTimeMs: result.processingTimeMs
      });

      return result;

    } catch (error) {
      const processingTimeMs = Date.now() - startTime;
      
      this.logger.error('Webhook retry failed', {
        idempotencyKey,
        error: error instanceof Error ? error.message : 'Unknown error',
        processingTimeMs
      });

      throw error;
    }
  }

  /**
   * Get webhook processing statistics
   * 
   * @param timeRangeHours - Time range in hours
   * @returns Processing statistics
   */
  async getProcessingStatistics(timeRangeHours: number = 24): Promise<any> {
    return await this.processor.getProcessingStatistics(timeRangeHours);
  }

  /**
   * Get current metrics
   * 
   * @returns Current metrics
   */
  getCurrentMetrics(): WebhookProcessingMetrics {
    return { ...this.metrics };
  }

  /**
   * Clean up expired webhook events
   * 
   * @returns Number of cleaned up events
   */
  async cleanupExpiredEvents(): Promise<number> {
    this.logger.info('Starting cleanup of expired webhook events');
    
    const deletedCount = await this.processor.cleanupExpiredEvents();
    
    this.logger.info('Cleanup completed', { deletedCount });
    
    return deletedCount;
  }

  /**
   * Get webhook event details by idempotency key
   * 
   * @param idempotencyKey - The idempotency key
   * @returns Event details
   */
  async getWebhookEventDetails(idempotencyKey: string): Promise<any> {
    const { data, error } = await this.supabase
      .from('webhook_idempotency')
      .select('*')
      .eq('idempotency_key', idempotencyKey)
      .single();

    if (error) {
      throw new Error(`Failed to get webhook event details: ${error.message}`);
    }

    return data;
  }

  /**
   * List webhook events with filtering
   * 
   * @param filters - Filter options
   * @returns List of webhook events
   */
  async listWebhookEvents(filters: {
    source?: WebhookEventSource;
    eventType?: string;
    status?: string;
    studyId?: string;
    responseId?: string;
    limit?: number;
    offset?: number;
  } = {}): Promise<any[]> {
    let query = this.supabase
      .from('webhook_idempotency')
      .select('*');

    if (filters.source) {
      query = query.eq('event_source', filters.source);
    }

    if (filters.eventType) {
      query = query.eq('event_type', filters.eventType);
    }

    if (filters.status) {
      query = query.eq('status', filters.status);
    }

    if (filters.studyId) {
      query = query.eq('related_study_id', filters.studyId);
    }

    if (filters.responseId) {
      query = query.eq('related_response_id', filters.responseId);
    }

    query = query
      .order('created_at', { ascending: false })
      .limit(filters.limit || 100);

    if (filters.offset) {
      query = query.range(filters.offset, filters.offset + (filters.limit || 100) - 1);
    }

    const { data, error } = await query;

    if (error) {
      throw new Error(`Failed to list webhook events: ${error.message}`);
    }

    return data || [];
  }

  /**
   * Validate webhook idempotency key
   * 
   * @param key - The idempotency key to validate
   * @returns Validation result
   */
  validateIdempotencyKey(key: string): boolean {
    return WebhookIdempotencyKeyGenerator.validateKey(key);
  }

  /**
   * Parse idempotency key components
   * 
   * @param key - The idempotency key
   * @returns Parsed components
   */
  parseIdempotencyKey(key: string): { source?: string; eventType?: string } {
    return WebhookIdempotencyKeyGenerator.parseKey(key);
  }

  /**
   * Shutdown the service gracefully
   */
  shutdown(): void {
    if (this.metricsInterval) {
      clearInterval(this.metricsInterval);
    }
    
    this.logger.info('Webhook idempotency service shutting down');
  }

  /**
   * Parse room name to extract study and response IDs
   * 
   * @param roomName - The room name
   * @returns Parsed IDs
   */
  private parseRoomName(roomName: string): { studyId?: string; responseId?: string } {
    const pattern = /^studyId_([^_]+)_responseId_([^_]+)$/;
    const match = roomName.match(pattern);
    
    if (!match) {
      return { studyId: undefined, responseId: undefined };
    }
    
    return {
      studyId: match[1],
      responseId: match[2]
    };
  }

  /**
   * Update processing metrics
   * 
   * @param result - The processing result
   * @param startTime - Processing start time
   */
  private updateMetrics(result: WebhookProcessingResult, startTime: number): void {
    if (!this.config.enableMetrics) return;

    this.metrics.totalProcessed++;

    if (result.success) {
      this.metrics.totalSuccess++;
    } else {
      this.metrics.totalFailure++;
    }

    if (result.wasAlreadyProcessed) {
      this.metrics.totalDuplicate++;
    }

    const processingTimeMs = result.processingTimeMs || (Date.now() - startTime);
    
    // Update average processing time (simple running average)
    this.metrics.averageProcessingTime = 
      (this.metrics.averageProcessingTime * (this.metrics.totalProcessed - 1) + processingTimeMs) / 
      this.metrics.totalProcessed;

    // Update event counts by source and type
    const { source, eventType } = WebhookIdempotencyKeyGenerator.parseKey(result.idempotencyKey);
    
    if (source) {
      this.metrics.eventsBySource[source] = (this.metrics.eventsBySource[source] || 0) + 1;
    }
    
    if (eventType) {
      this.metrics.eventsByType[eventType] = (this.metrics.eventsByType[eventType] || 0) + 1;
    }
  }

  /**
   * Update error metrics
   * 
   * @param error - The error
   * @param source - The event source
   * @param eventType - The event type
   */
  private updateErrorMetrics(error: any, source: WebhookEventSource, eventType: string): void {
    if (!this.config.enableMetrics) return;

    const errorType = error instanceof Error ? error.constructor.name : 'UnknownError';
    const errorKey = `${source}_${eventType}_${errorType}`;
    
    this.metrics.errorsByType[errorKey] = (this.metrics.errorsByType[errorKey] || 0) + 1;
  }

  /**
   * Start metrics collection
   */
  private startMetricsCollection(): void {
    this.metricsInterval = setInterval(() => {
      this.logger.debug('Current webhook processing metrics', this.metrics);
    }, this.config.metricsCollectionInterval);
  }
}

export default WebhookIdempotencyService;