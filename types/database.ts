// Database types for webhook idempotency system
// This is a simplified version - adapt to your actual database types

export interface Database {
  public: {
    Tables: {
      webhook_idempotency: {
        Row: {
          id: string;
          idempotency_key: string;
          event_source: 'livekit' | 'gladia' | 'azure' | 'stripe' | 'supabase';
          event_type: string;
          external_event_id: string | null;
          status: 'pending' | 'processing' | 'completed' | 'failed' | 'skipped';
          request_method: string;
          request_headers: any;
          request_body: any;
          response_status: number | null;
          response_body: any;
          response_headers: any;
          processing_started_at: string | null;
          processing_completed_at: string | null;
          processing_duration_ms: number | null;
          error_message: string | null;
          error_details: any;
          retry_count: number;
          last_retry_at: string | null;
          related_study_id: string | null;
          related_response_id: string | null;
          related_egress_id: string | null;
          related_room_name: string | null;
          created_at: string;
          updated_at: string;
          expires_at: string;
        };
        Insert: {
          id?: string;
          idempotency_key: string;
          event_source: 'livekit' | 'gladia' | 'azure' | 'stripe' | 'supabase';
          event_type: string;
          external_event_id?: string | null;
          status?: 'pending' | 'processing' | 'completed' | 'failed' | 'skipped';
          request_method: string;
          request_headers: any;
          request_body: any;
          response_status?: number | null;
          response_body?: any;
          response_headers?: any;
          processing_started_at?: string | null;
          processing_completed_at?: string | null;
          processing_duration_ms?: number | null;
          error_message?: string | null;
          error_details?: any;
          retry_count?: number;
          last_retry_at?: string | null;
          related_study_id?: string | null;
          related_response_id?: string | null;
          related_egress_id?: string | null;
          related_room_name?: string | null;
          created_at?: string;
          updated_at?: string;
          expires_at?: string;
        };
        Update: {
          id?: string;
          idempotency_key?: string;
          event_source?: 'livekit' | 'gladia' | 'azure' | 'stripe' | 'supabase';
          event_type?: string;
          external_event_id?: string | null;
          status?: 'pending' | 'processing' | 'completed' | 'failed' | 'skipped';
          request_method?: string;
          request_headers?: any;
          request_body?: any;
          response_status?: number | null;
          response_body?: any;
          response_headers?: any;
          processing_started_at?: string | null;
          processing_completed_at?: string | null;
          processing_duration_ms?: number | null;
          error_message?: string | null;
          error_details?: any;
          retry_count?: number;
          last_retry_at?: string | null;
          related_study_id?: string | null;
          related_response_id?: string | null;
          related_egress_id?: string | null;
          related_room_name?: string | null;
          created_at?: string;
          updated_at?: string;
          expires_at?: string;
        };
        Relationships: [];
      };
      studies_participant_responses: {
        Row: {
          id: string;
          audio_recording_url: string | null;
          content: any | null;
          created_at: string;
          demographics: any | null;
          egress_id: string | null;
          email: string | null;
          include_in_analysis: boolean;
          is_complete: boolean;
          language: string | null;
          metadata: any | null;
          mode: string;
          participant_name: string | null;
          status: string | null;
          study_id: string;
          transcript: any | null;
          transcription_job_id: string | null;
          transcription_job_started_at: string | null;
          updated_at: string;
          video_recording_url: string | null;
          azure_upload_status: string | null;
          azure_upload_error: string | null;
          azure_upload_last_attempt: string | null;
        };
        Insert: {
          id?: string;
          audio_recording_url?: string | null;
          content?: any | null;
          created_at?: string;
          demographics?: any | null;
          egress_id?: string | null;
          email?: string | null;
          include_in_analysis?: boolean;
          is_complete?: boolean;
          language?: string | null;
          metadata?: any | null;
          mode: string;
          participant_name?: string | null;
          status?: string | null;
          study_id: string;
          transcript?: any | null;
          transcription_job_id?: string | null;
          transcription_job_started_at?: string | null;
          updated_at?: string;
          video_recording_url?: string | null;
          azure_upload_status?: string | null;
          azure_upload_error?: string | null;
          azure_upload_last_attempt?: string | null;
        };
        Update: {
          id?: string;
          audio_recording_url?: string | null;
          content?: any | null;
          created_at?: string;
          demographics?: any | null;
          egress_id?: string | null;
          email?: string | null;
          include_in_analysis?: boolean;
          is_complete?: boolean;
          language?: string | null;
          metadata?: any | null;
          mode?: string;
          participant_name?: string | null;
          status?: string | null;
          study_id?: string;
          transcript?: any | null;
          transcription_job_id?: string | null;
          transcription_job_started_at?: string | null;
          updated_at?: string;
          video_recording_url?: string | null;
          azure_upload_status?: string | null;
          azure_upload_error?: string | null;
          azure_upload_last_attempt?: string | null;
        };
        Relationships: [];
      };
    };
    Functions: {
      cleanup_expired_webhook_events: {
        Args: {};
        Returns: { deleted_count: number }[];
      };
    };
  };
}

export type WebhookIdempotencyRow = Database['public']['Tables']['webhook_idempotency']['Row'];
export type WebhookIdempotencyInsert = Database['public']['Tables']['webhook_idempotency']['Insert'];
export type WebhookIdempotencyUpdate = Database['public']['Tables']['webhook_idempotency']['Update'];

export type StudiesParticipantResponseRow = Database['public']['Tables']['studies_participant_responses']['Row'];
export type StudiesParticipantResponseInsert = Database['public']['Tables']['studies_participant_responses']['Insert'];
export type StudiesParticipantResponseUpdate = Database['public']['Tables']['studies_participant_responses']['Update'];