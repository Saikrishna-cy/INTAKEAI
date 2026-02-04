-- Webhook Idempotency System Database Schema
-- This table tracks webhook events to ensure idempotent processing

-- Create enum for webhook event processing status
CREATE TYPE webhook_processing_status AS ENUM (
    'pending',      -- Event received but not yet processed
    'processing',   -- Event is currently being processed
    'completed',    -- Event processed successfully
    'failed',       -- Event processing failed
    'skipped'       -- Event was skipped (duplicate or invalid)
);

-- Create enum for webhook event source
CREATE TYPE webhook_event_source AS ENUM (
    'livekit',      -- LiveKit webhook events
    'gladia',       -- Gladia callback events
    'azure',        -- Azure Storage events
    'stripe',       -- Stripe webhook events
    'supabase'      -- Supabase webhook events
);

-- Main webhook idempotency table
CREATE TABLE webhook_idempotency (
    -- Primary key: UUID for internal tracking
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    
    -- Idempotency key: unique identifier for the webhook event
    -- This is generated based on event source, type, and identifying data
    idempotency_key TEXT NOT NULL,
    
    -- Event source (livekit, gladia, etc.)
    event_source webhook_event_source NOT NULL,
    
    -- Event type (e.g., 'egress_ended', 'egress_started', 'transcription_completed')
    event_type TEXT NOT NULL,
    
    -- Unique event identifier from the source system
    external_event_id TEXT,
    
    -- Processing status
    status webhook_processing_status NOT NULL DEFAULT 'pending',
    
    -- Request metadata
    request_method TEXT NOT NULL DEFAULT 'POST',
    request_headers JSONB,
    request_body JSONB,
    
    -- Response metadata
    response_status INTEGER,
    response_body JSONB,
    response_headers JSONB,
    
    -- Processing metadata
    processing_started_at TIMESTAMP WITH TIME ZONE,
    processing_completed_at TIMESTAMP WITH TIME ZONE,
    processing_duration_ms INTEGER,
    
    -- Error information
    error_message TEXT,
    error_details JSONB,
    retry_count INTEGER DEFAULT 0,
    last_retry_at TIMESTAMP WITH TIME ZONE,
    
    -- Related entity information (for easier querying)
    related_study_id TEXT,
    related_response_id TEXT,
    related_egress_id TEXT,
    related_room_name TEXT,
    
    -- Audit fields
    created_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW(),
    
    -- Cleanup metadata
    expires_at TIMESTAMP WITH TIME ZONE DEFAULT (NOW() + INTERVAL '30 days')
);

-- Indexes for efficient lookup and querying

-- Primary idempotency lookup index (most important)
CREATE UNIQUE INDEX idx_webhook_idempotency_key ON webhook_idempotency (idempotency_key);

-- Composite index for event source and type (for monitoring)
CREATE INDEX idx_webhook_source_type ON webhook_idempotency (event_source, event_type);

-- Index for external event ID lookup
CREATE INDEX idx_webhook_external_event_id ON webhook_idempotency (external_event_id) WHERE external_event_id IS NOT NULL;

-- Index for status-based queries (processing monitoring)
CREATE INDEX idx_webhook_status ON webhook_idempotency (status);

-- Index for related entities (business logic queries)
CREATE INDEX idx_webhook_related_study ON webhook_idempotency (related_study_id) WHERE related_study_id IS NOT NULL;
CREATE INDEX idx_webhook_related_response ON webhook_idempotency (related_response_id) WHERE related_response_id IS NOT NULL;
CREATE INDEX idx_webhook_related_egress ON webhook_idempotency (related_egress_id) WHERE related_egress_id IS NOT NULL;
CREATE INDEX idx_webhook_related_room ON webhook_idempotency (related_room_name) WHERE related_room_name IS NOT NULL;

-- Index for cleanup operations (TTL-like behavior)
CREATE INDEX idx_webhook_expires_at ON webhook_idempotency (expires_at);

-- Index for performance monitoring
CREATE INDEX idx_webhook_created_at ON webhook_idempotency (created_at);
CREATE INDEX idx_webhook_processing_duration ON webhook_idempotency (processing_duration_ms) WHERE processing_duration_ms IS NOT NULL;

-- Composite index for failed events (troubleshooting)
CREATE INDEX idx_webhook_failed_events ON webhook_idempotency (status, event_source, event_type, created_at) WHERE status IN ('failed', 'processing');

-- Function to automatically update the updated_at timestamp
CREATE OR REPLACE FUNCTION update_webhook_idempotency_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- Trigger to automatically update updated_at on row changes
CREATE TRIGGER webhook_idempotency_updated_at_trigger
    BEFORE UPDATE ON webhook_idempotency
    FOR EACH ROW
    EXECUTE FUNCTION update_webhook_idempotency_updated_at();

-- Function for cleanup of expired webhook events
CREATE OR REPLACE FUNCTION cleanup_expired_webhook_events()
RETURNS TABLE(deleted_count INTEGER) AS $$
DECLARE
    deleted_rows INTEGER;
BEGIN
    DELETE FROM webhook_idempotency 
    WHERE expires_at < NOW() 
    AND status IN ('completed', 'failed', 'skipped');
    
    GET DIAGNOSTICS deleted_rows = ROW_COUNT;
    RETURN QUERY SELECT deleted_rows;
END;
$$ LANGUAGE plpgsql;

-- Create a scheduled job to run cleanup (requires pg_cron extension)
-- This is optional and depends on your PostgreSQL setup
-- SELECT cron.schedule('webhook-cleanup', '0 2 * * *', 'SELECT cleanup_expired_webhook_events();');

-- RLS (Row Level Security) policies for webhook_idempotency table
-- These are optional but recommended for multi-tenant applications
ALTER TABLE webhook_idempotency ENABLE ROW LEVEL SECURITY;

-- Policy for service role (full access)
CREATE POLICY "Service role can manage webhook idempotency" ON webhook_idempotency
    FOR ALL USING (auth.role() = 'service_role');

-- Policy for authenticated users (read-only access to their own data)
CREATE POLICY "Users can read their own webhook events" ON webhook_idempotency
    FOR SELECT USING (
        auth.role() = 'authenticated' AND 
        related_study_id IN (
            SELECT id FROM studies WHERE user_id = auth.uid()
        )
    );

-- Comments for documentation
COMMENT ON TABLE webhook_idempotency IS 'Tracks webhook events for idempotent processing across all webhook sources';
COMMENT ON COLUMN webhook_idempotency.idempotency_key IS 'Unique key generated from event source, type, and identifying data';
COMMENT ON COLUMN webhook_idempotency.event_source IS 'Source system that generated the webhook event';
COMMENT ON COLUMN webhook_idempotency.external_event_id IS 'Unique identifier from the source system';
COMMENT ON COLUMN webhook_idempotency.status IS 'Current processing status of the webhook event';
COMMENT ON COLUMN webhook_idempotency.processing_duration_ms IS 'Time taken to process the event in milliseconds';
COMMENT ON COLUMN webhook_idempotency.expires_at IS 'Timestamp when this record can be safely deleted';
COMMENT ON FUNCTION cleanup_expired_webhook_events() IS 'Removes expired webhook events that have been processed';