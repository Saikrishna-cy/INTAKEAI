# Webhook Idempotency System

A comprehensive webhook idempotency system designed to ensure that webhook events are processed exactly once, even in the presence of network issues, retries, and concurrent requests.

## Features

- **Idempotent Processing**: Ensures each webhook event is processed exactly once
- **Race Condition Prevention**: Handles concurrent requests safely using database constraints
- **Atomic Operations**: All processing happens within database transactions
- **Comprehensive Error Handling**: Detailed error tracking and retry mechanisms
- **Performance Monitoring**: Built-in metrics and statistics
- **Automatic Cleanup**: Configurable cleanup strategy for old events
- **Multi-Source Support**: Handles webhooks from LiveKit, Gladia, and other sources

## Architecture

### Components

1. **Database Schema** (`idempotency-schema.sql`)
   - `webhook_idempotency` table with proper indexes
   - Status tracking and metadata storage
   - Automatic cleanup functions

2. **Idempotency Key Generator** (`idempotency-key-generator.ts`)
   - Deterministic key generation
   - Source-specific key generation for LiveKit and Gladia
   - Collision-resistant and human-readable keys

3. **Atomic Processor** (`atomic-processor.ts`)
   - Database transaction management
   - Race condition prevention
   - Retry logic and timeout handling

4. **Idempotency Service** (`idempotency-service.ts`)
   - High-level API for webhook processing
   - Metrics collection and logging
   - Service orchestration

5. **Cleanup Strategy** (`cleanup-strategy.ts`)
   - Automated cleanup of old events
   - Configurable retention policies
   - Archiving support

## Setup

### 1. Database Setup

First, run the database schema to create the necessary tables and functions:

```sql
-- Run the contents of idempotency-schema.sql
-- This creates the webhook_idempotency table and related functions
```

### 2. Install Dependencies

```bash
npm install @supabase/supabase-js
```

### 3. Environment Variables

```env
SUPABASE_URL=your-supabase-url
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
LIVEKIT_API_KEY=your-livekit-api-key
LIVEKIT_API_SECRET=your-livekit-api-secret
GLADIA_API_KEY=your-gladia-api-key
GLADIA_CALLBACK_URL=your-gladia-callback-url
```

## Usage

### Basic Usage

```typescript
import { WebhookIdempotencyService } from './webhooks/idempotency-service';
import { getSupabaseServerAdminClient } from '@kit/supabase/server-admin-client';

// Initialize the service
const supabase = getSupabaseServerAdminClient();
const idempotencyService = new WebhookIdempotencyService(supabase);

// Process a LiveKit webhook
const result = await idempotencyService.processLiveKitWebhook(
  livekitEvent,
  requestHeaders,
  async (context, supabase) => {
    // Your webhook processing logic here
    return await processWebhookEvent(context, supabase);
  }
);

console.log('Processing result:', result);
```

### Integration with Existing Webhook Handler

Replace your existing webhook handler with the integrated version:

```typescript
// Use the integrated-transcribe-video-route.ts
// It includes idempotency handling built-in
```

### Manual Cleanup

```typescript
import { WebhookCleanupManager } from './webhooks/cleanup-strategy';

const cleanupManager = new WebhookCleanupManager(supabase, {
  completedEventRetentionDays: 30,
  failedEventRetentionDays: 7,
  enableLogging: true
});

// Start automated cleanup
cleanupManager.start();

// Or run cleanup manually
const stats = await cleanupManager.runCleanup();
console.log('Cleanup stats:', stats);
```

## Configuration

### Idempotency Service Configuration

```typescript
const config = {
  maxRetries: 3,
  retryDelayMs: 1000,
  timeoutMs: 60000,
  cleanupAfterDays: 30,
  enablePessimisticLocking: true,
  enableMetrics: true,
  enableLogging: true,
  logLevel: 'info' as const,
  metricsCollectionInterval: 60000
};

const service = new WebhookIdempotencyService(supabase, config);
```

### Cleanup Configuration

```typescript
const cleanupConfig = {
  cleanupIntervalMs: 24 * 60 * 60 * 1000, // 24 hours
  completedEventRetentionDays: 30,
  failedEventRetentionDays: 7,
  batchSize: 100,
  maxEventsPerRun: 1000,
  enableLogging: true,
  enableArchiving: false,
  aggressiveCleanupEventTypes: ['room_finished', 'participant_left'],
  aggressiveCleanupRetentionDays: 1
};
```

## API Reference

### WebhookIdempotencyService

#### Methods

- `processLiveKitWebhook(event, headers, processingFunction)` - Process LiveKit webhook
- `processGladiaWebhook(event, headers, processingFunction)` - Process Gladia webhook
- `processGenericWebhook(source, eventType, eventId, body, headers, processingFunction)` - Process generic webhook
- `retryFailedWebhook(idempotencyKey, processingFunction)` - Retry failed webhook
- `getProcessingStatistics(timeRangeHours)` - Get processing statistics
- `getCurrentMetrics()` - Get current metrics
- `cleanupExpiredEvents()` - Clean up expired events

### WebhookCleanupManager

#### Methods

- `start()` - Start automated cleanup
- `stop()` - Stop automated cleanup
- `runCleanup()` - Run cleanup manually
- `getCleanupStats()` - Get cleanup statistics
- `getProcessingStats(timeRangeHours)` - Get processing statistics
- `getHealthMetrics()` - Get combined health metrics

## Monitoring

### Health Check Endpoint

```typescript
// GET /api/transcribe-video
// Returns health status and statistics
{
  "status": "healthy",
  "service": "transcribe-video-webhook",
  "idempotencyEnabled": true,
  "stats": {
    "totalEvents": 1250,
    "completedEvents": 1180,
    "failedEvents": 70,
    "processingEvents": 0,
    "averageProcessingTimeMs": 1250
  }
}
```

### Metrics Collection

The service automatically collects metrics including:
- Total events processed
- Success/failure rates
- Processing times
- Events by source and type
- Error distribution

### Logging

Comprehensive logging at multiple levels:
- `debug`: Detailed processing information
- `info`: General processing events
- `warn`: Potential issues
- `error`: Processing failures

## Error Handling

### Idempotency Errors

- **Duplicate Processing**: Returns previous result if already processed
- **Concurrent Processing**: Handles race conditions safely
- **Processing Timeout**: Marks long-running processes as failed
- **Invalid Keys**: Validates idempotency key format

### Database Errors

- **Connection Issues**: Retries with exponential backoff
- **Transaction Failures**: Rolls back and retries
- **Constraint Violations**: Handles unique key conflicts

### Processing Errors

- **Application Errors**: Marks event as failed with detailed error info
- **Network Errors**: Retries with configurable limits
- **Timeout Errors**: Marks as failed after timeout period

## Best Practices

1. **Key Generation**: Use deterministic key generation for consistency
2. **Transaction Management**: Keep transactions short and focused
3. **Error Handling**: Provide detailed error information for debugging
4. **Monitoring**: Monitor processing statistics and cleanup health
5. **Cleanup**: Configure appropriate retention policies
6. **Testing**: Test idempotency behavior thoroughly

## Testing

### Unit Tests

```typescript
// Test idempotency key generation
const key1 = WebhookIdempotencyKeyGenerator.generateLiveKitKey(event);
const key2 = WebhookIdempotencyKeyGenerator.generateLiveKitKey(event);
expect(key1).toBe(key2); // Should be identical

// Test uniqueness
const differentEvent = { ...event, id: 'different-id' };
const key3 = WebhookIdempotencyKeyGenerator.generateLiveKitKey(differentEvent);
expect(key1).not.toBe(key3); // Should be different
```

### Integration Tests

```typescript
// Test duplicate processing
const result1 = await service.processLiveKitWebhook(event, headers, processor);
const result2 = await service.processLiveKitWebhook(event, headers, processor);

expect(result1.success).toBe(true);
expect(result2.wasAlreadyProcessed).toBe(true);
```

## Performance Considerations

1. **Database Indexes**: Ensure proper indexes on idempotency_key and status
2. **Connection Pooling**: Use connection pooling for database access
3. **Batch Processing**: Process cleanup in batches to avoid blocking
4. **Monitoring**: Monitor processing times and adjust timeouts accordingly
5. **Cleanup**: Regular cleanup prevents table bloat

## Security Considerations

1. **Authentication**: Ensure webhook endpoints are properly authenticated
2. **Data Sanitization**: Sanitize webhook data before processing
3. **Rate Limiting**: Implement rate limiting to prevent abuse
4. **Logging**: Avoid logging sensitive information
5. **Access Control**: Use proper database permissions

## Troubleshooting

### Common Issues

1. **Duplicate Processing**: Check idempotency key generation logic
2. **High Failure Rate**: Review error logs and processing timeouts
3. **Database Locks**: Monitor for long-running transactions
4. **Memory Usage**: Ensure proper cleanup of old events

### Debugging

1. Enable debug logging for detailed processing information
2. Check webhook event statistics for patterns
3. Monitor database performance and query plans
4. Review error distribution by type and source

## Contributing

1. Follow TypeScript best practices
2. Add comprehensive tests for new features
3. Update documentation for API changes
4. Monitor performance impact of changes
5. Ensure backward compatibility