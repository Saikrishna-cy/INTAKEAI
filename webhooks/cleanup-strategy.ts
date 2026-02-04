import { SupabaseClient } from '@supabase/supabase-js';
import { Database } from '../types/database';
import { WebhookIdempotencyService } from './idempotency-service';

/**
 * Configuration for webhook cleanup strategy
 */
export interface WebhookCleanupConfig {
  // How often to run cleanup (in milliseconds)
  cleanupIntervalMs: number;
  
  // How old events must be before cleanup (in days)
  completedEventRetentionDays: number;
  failedEventRetentionDays: number;
  
  // Batch size for cleanup operations
  batchSize: number;
  
  // Maximum number of events to clean per run
  maxEventsPerRun: number;
  
  // Enable detailed logging
  enableLogging: boolean;
  
  // Preserve events for specific studies/responses
  preserveForStudyIds: string[];
  preserveForResponseIds: string[];
  
  // Archive old events instead of deleting
  enableArchiving: boolean;
  archiveTableName: string;
  
  // Cleanup specific event types more aggressively
  aggressiveCleanupEventTypes: string[];
  aggressiveCleanupRetentionDays: number;
}

/**
 * Default cleanup configuration
 */
const DEFAULT_CLEANUP_CONFIG: WebhookCleanupConfig = {
  cleanupIntervalMs: 24 * 60 * 60 * 1000, // 24 hours
  completedEventRetentionDays: 30,
  failedEventRetentionDays: 7,
  batchSize: 100,
  maxEventsPerRun: 1000,
  enableLogging: true,
  preserveForStudyIds: [],
  preserveForResponseIds: [],
  enableArchiving: false,
  archiveTableName: 'webhook_idempotency_archive',
  aggressiveCleanupEventTypes: ['room_finished', 'participant_left'],
  aggressiveCleanupRetentionDays: 1
};

/**
 * Cleanup statistics interface
 */
export interface CleanupStatistics {
  totalEventsProcessed: number;
  completedEventsDeleted: number;
  failedEventsDeleted: number;
  archivedEvents: number;
  preservedEvents: number;
  errors: number;
  executionTimeMs: number;
  lastRunAt: string;
  nextRunAt: string;
}

/**
 * Webhook cleanup service
 */
export class WebhookCleanupService {
  private supabase: SupabaseClient<Database>;
  private config: WebhookCleanupConfig;
  private cleanupInterval?: NodeJS.Timeout;
  private isRunning: boolean = false;
  private lastCleanupStats?: CleanupStatistics;

  constructor(
    supabase: SupabaseClient<Database>,
    config: Partial<WebhookCleanupConfig> = {}
  ) {
    this.supabase = supabase;
    this.config = { ...DEFAULT_CLEANUP_CONFIG, ...config };
  }

  /**
   * Start the automated cleanup process
   */
  start(): void {
    if (this.cleanupInterval) {
      this.log('Cleanup service already running');
      return;
    }

    this.log('Starting webhook cleanup service', {
      interval: this.config.cleanupIntervalMs,
      completedRetention: this.config.completedEventRetentionDays,
      failedRetention: this.config.failedEventRetentionDays
    });

    // Run cleanup immediately
    this.runCleanup();

    // Schedule periodic cleanup
    this.cleanupInterval = setInterval(() => {
      this.runCleanup();
    }, this.config.cleanupIntervalMs);
  }

  /**
   * Stop the automated cleanup process
   */
  stop(): void {
    if (this.cleanupInterval) {
      clearInterval(this.cleanupInterval);
      this.cleanupInterval = undefined;
      this.log('Webhook cleanup service stopped');
    }
  }

  /**
   * Run cleanup once manually
   */
  async runCleanup(): Promise<CleanupStatistics> {
    if (this.isRunning) {
      this.log('Cleanup already in progress, skipping');
      return this.lastCleanupStats || this.createEmptyStats();
    }

    this.isRunning = true;
    const startTime = Date.now();

    try {
      this.log('Starting webhook cleanup run');

      const stats: CleanupStatistics = {
        totalEventsProcessed: 0,
        completedEventsDeleted: 0,
        failedEventsDeleted: 0,
        archivedEvents: 0,
        preservedEvents: 0,
        errors: 0,
        executionTimeMs: 0,
        lastRunAt: new Date().toISOString(),
        nextRunAt: new Date(Date.now() + this.config.cleanupIntervalMs).toISOString()
      };

      // Clean up completed events
      const completedCleanup = await this.cleanupCompletedEvents();
      stats.completedEventsDeleted = completedCleanup.deleted;
      stats.archivedEvents += completedCleanup.archived;
      stats.preservedEvents += completedCleanup.preserved;
      stats.errors += completedCleanup.errors;

      // Clean up failed events
      const failedCleanup = await this.cleanupFailedEvents();
      stats.failedEventsDeleted = failedCleanup.deleted;
      stats.archivedEvents += failedCleanup.archived;
      stats.preservedEvents += failedCleanup.preserved;
      stats.errors += failedCleanup.errors;

      // Clean up aggressive cleanup event types
      const aggressiveCleanup = await this.cleanupAggressiveEvents();
      stats.completedEventsDeleted += aggressiveCleanup.deleted;
      stats.archivedEvents += aggressiveCleanup.archived;
      stats.preservedEvents += aggressiveCleanup.preserved;
      stats.errors += aggressiveCleanup.errors;

      stats.totalEventsProcessed = stats.completedEventsDeleted + stats.failedEventsDeleted + stats.preservedEvents;
      stats.executionTimeMs = Date.now() - startTime;

      this.lastCleanupStats = stats;

      this.log('Cleanup completed', stats);

      return stats;

    } catch (error) {
      this.log('Cleanup failed', { error: error instanceof Error ? error.message : 'Unknown error' });
      
      const errorStats = this.createEmptyStats();
      errorStats.errors = 1;
      errorStats.executionTimeMs = Date.now() - startTime;
      errorStats.lastRunAt = new Date().toISOString();
      errorStats.nextRunAt = new Date(Date.now() + this.config.cleanupIntervalMs).toISOString();

      return errorStats;

    } finally {
      this.isRunning = false;
    }
  }

  /**
   * Clean up completed events
   */
  private async cleanupCompletedEvents(): Promise<{
    deleted: number;
    archived: number;
    preserved: number;
    errors: number;
  }> {
    const cutoffDate = new Date(
      Date.now() - (this.config.completedEventRetentionDays * 24 * 60 * 60 * 1000)
    ).toISOString();

    return await this.cleanupEventsByStatus(['completed'], cutoffDate);
  }

  /**
   * Clean up failed events
   */
  private async cleanupFailedEvents(): Promise<{
    deleted: number;
    archived: number;
    preserved: number;
    errors: number;
  }> {
    const cutoffDate = new Date(
      Date.now() - (this.config.failedEventRetentionDays * 24 * 60 * 60 * 1000)
    ).toISOString();

    return await this.cleanupEventsByStatus(['failed'], cutoffDate);
  }

  /**
   * Clean up aggressive cleanup event types
   */
  private async cleanupAggressiveEvents(): Promise<{
    deleted: number;
    archived: number;
    preserved: number;
    errors: number;
  }> {
    if (this.config.aggressiveCleanupEventTypes.length === 0) {
      return { deleted: 0, archived: 0, preserved: 0, errors: 0 };
    }

    const cutoffDate = new Date(
      Date.now() - (this.config.aggressiveCleanupRetentionDays * 24 * 60 * 60 * 1000)
    ).toISOString();

    return await this.cleanupEventsByTypes(this.config.aggressiveCleanupEventTypes, cutoffDate);
  }

  /**
   * Clean up events by status
   */
  private async cleanupEventsByStatus(
    statuses: string[],
    cutoffDate: string
  ): Promise<{
    deleted: number;
    archived: number;
    preserved: number;
    errors: number;
  }> {
    const result = { deleted: 0, archived: 0, preserved: 0, errors: 0 };

    try {
      // Get events to cleanup
      const { data: events, error } = await this.supabase
        .from('webhook_idempotency')
        .select('*')
        .in('status', statuses)
        .lt('created_at', cutoffDate)
        .limit(this.config.maxEventsPerRun);

      if (error) {
        this.log('Error fetching events for cleanup', { error: error.message });
        result.errors++;
        return result;
      }

      if (!events || events.length === 0) {
        this.log('No events found for cleanup', { statuses, cutoffDate });
        return result;
      }

      this.log(`Found ${events.length} events for cleanup`, { statuses });

      // Process events in batches
      for (let i = 0; i < events.length; i += this.config.batchSize) {
        const batch = events.slice(i, i + this.config.batchSize);
        const batchResult = await this.processBatch(batch);
        
        result.deleted += batchResult.deleted;
        result.archived += batchResult.archived;
        result.preserved += batchResult.preserved;
        result.errors += batchResult.errors;
      }

      return result;

    } catch (error) {
      this.log('Error in cleanup by status', { error: error instanceof Error ? error.message : 'Unknown error' });
      result.errors++;
      return result;
    }
  }

  /**
   * Clean up events by types
   */
  private async cleanupEventsByTypes(
    eventTypes: string[],
    cutoffDate: string
  ): Promise<{
    deleted: number;
    archived: number;
    preserved: number;
    errors: number;
  }> {
    const result = { deleted: 0, archived: 0, preserved: 0, errors: 0 };

    try {
      // Get events to cleanup
      const { data: events, error } = await this.supabase
        .from('webhook_idempotency')
        .select('*')
        .in('event_type', eventTypes)
        .lt('created_at', cutoffDate)
        .limit(this.config.maxEventsPerRun);

      if (error) {
        this.log('Error fetching events for cleanup by type', { error: error.message });
        result.errors++;
        return result;
      }

      if (!events || events.length === 0) {
        this.log('No events found for cleanup by type', { eventTypes, cutoffDate });
        return result;
      }

      this.log(`Found ${events.length} events for cleanup by type`, { eventTypes });

      // Process events in batches
      for (let i = 0; i < events.length; i += this.config.batchSize) {
        const batch = events.slice(i, i + this.config.batchSize);
        const batchResult = await this.processBatch(batch);
        
        result.deleted += batchResult.deleted;
        result.archived += batchResult.archived;
        result.preserved += batchResult.preserved;
        result.errors += batchResult.errors;
      }

      return result;

    } catch (error) {
      this.log('Error in cleanup by type', { error: error instanceof Error ? error.message : 'Unknown error' });
      result.errors++;
      return result;
    }
  }

  /**
   * Process a batch of events
   */
  private async processBatch(events: any[]): Promise<{
    deleted: number;
    archived: number;
    preserved: number;
    errors: number;
  }> {
    const result = { deleted: 0, archived: 0, preserved: 0, errors: 0 };

    for (const event of events) {
      try {
        // Check if event should be preserved
        if (this.shouldPreserveEvent(event)) {
          result.preserved++;
          continue;
        }

        // Archive if enabled
        if (this.config.enableArchiving) {
          await this.archiveEvent(event);
          result.archived++;
        }

        // Delete the event
        await this.deleteEvent(event.id);
        result.deleted++;

      } catch (error) {
        this.log('Error processing event', { 
          eventId: event.id, 
          error: error instanceof Error ? error.message : 'Unknown error' 
        });
        result.errors++;
      }
    }

    return result;
  }

  /**
   * Check if an event should be preserved
   */
  private shouldPreserveEvent(event: any): boolean {
    // Preserve events for specific studies
    if (this.config.preserveForStudyIds.length > 0 && event.related_study_id) {
      if (this.config.preserveForStudyIds.includes(event.related_study_id)) {
        return true;
      }
    }

    // Preserve events for specific responses
    if (this.config.preserveForResponseIds.length > 0 && event.related_response_id) {
      if (this.config.preserveForResponseIds.includes(event.related_response_id)) {
        return true;
      }
    }

    // Preserve events that are still processing
    if (event.status === 'processing') {
      return true;
    }

    return false;
  }

  /**
   * Archive an event to the archive table
   */
  private async archiveEvent(event: any): Promise<void> {
    const { error } = await this.supabase
      .from(this.config.archiveTableName)
      .insert({
        ...event,
        archived_at: new Date().toISOString()
      });

    if (error) {
      throw new Error(`Failed to archive event: ${error.message}`);
    }
  }

  /**
   * Delete an event from the main table
   */
  private async deleteEvent(eventId: string): Promise<void> {
    const { error } = await this.supabase
      .from('webhook_idempotency')
      .delete()
      .eq('id', eventId);

    if (error) {
      throw new Error(`Failed to delete event: ${error.message}`);
    }
  }

  /**
   * Get cleanup statistics
   */
  getLastCleanupStats(): CleanupStatistics | undefined {
    return this.lastCleanupStats;
  }

  /**
   * Create empty stats object
   */
  private createEmptyStats(): CleanupStatistics {
    return {
      totalEventsProcessed: 0,
      completedEventsDeleted: 0,
      failedEventsDeleted: 0,
      archivedEvents: 0,
      preservedEvents: 0,
      errors: 0,
      executionTimeMs: 0,
      lastRunAt: new Date().toISOString(),
      nextRunAt: new Date(Date.now() + this.config.cleanupIntervalMs).toISOString()
    };
  }

  /**
   * Log helper method
   */
  private log(message: string, data?: any): void {
    if (this.config.enableLogging) {
      console.log(`[WEBHOOK-CLEANUP] ${message}`, data ? JSON.stringify(data, null, 2) : '');
    }
  }
}

/**
 * Cleanup management API
 */
export class WebhookCleanupManager {
  private cleanupService: WebhookCleanupService;
  private idempotencyService: WebhookIdempotencyService;

  constructor(
    supabase: SupabaseClient<Database>,
    cleanupConfig: Partial<WebhookCleanupConfig> = {}
  ) {
    this.cleanupService = new WebhookCleanupService(supabase, cleanupConfig);
    this.idempotencyService = new WebhookIdempotencyService(supabase);
  }

  /**
   * Start automated cleanup
   */
  start(): void {
    this.cleanupService.start();
  }

  /**
   * Stop automated cleanup
   */
  stop(): void {
    this.cleanupService.stop();
  }

  /**
   * Run cleanup manually
   */
  async runCleanup(): Promise<CleanupStatistics> {
    return await this.cleanupService.runCleanup();
  }

  /**
   * Get cleanup statistics
   */
  getCleanupStats(): CleanupStatistics | undefined {
    return this.cleanupService.getLastCleanupStats();
  }

  /**
   * Get processing statistics
   */
  async getProcessingStats(timeRangeHours: number = 24): Promise<any> {
    return await this.idempotencyService.getProcessingStatistics(timeRangeHours);
  }

  /**
   * Get combined health metrics
   */
  async getHealthMetrics(): Promise<{
    processing: any;
    cleanup: CleanupStatistics | undefined;
    isHealthy: boolean;
  }> {
    const processing = await this.getProcessingStats();
    const cleanup = this.getCleanupStats();
    
    const isHealthy = 
      processing.failedEvents < processing.totalEvents * 0.1 && // Less than 10% failure rate
      (cleanup?.errors || 0) === 0; // No cleanup errors

    return {
      processing,
      cleanup,
      isHealthy
    };
  }
}

export default WebhookCleanupService;