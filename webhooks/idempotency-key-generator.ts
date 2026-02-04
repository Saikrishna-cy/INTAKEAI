import { createHash } from 'crypto';

/**
 * Webhook event source types
 */
export enum WebhookEventSource {
  LIVEKIT = 'livekit',
  GLADIA = 'gladia',
  AZURE = 'azure',
  STRIPE = 'stripe',
  SUPABASE = 'supabase'
}

/**
 * Interface for webhook event data used in idempotency key generation
 */
export interface WebhookEventData {
  source: WebhookEventSource;
  eventType: string;
  eventId?: string;
  roomName?: string;
  egressId?: string;
  studyId?: string;
  responseId?: string;
  timestamp?: string | number;
  additionalData?: Record<string, any>;
}

/**
 * Interface for LiveKit webhook events
 */
export interface LiveKitWebhookEvent {
  id: string;
  event: string;
  createdAt: number;
  room?: {
    name: string;
    sid: string;
  };
  egressInfo?: {
    egressId: string;
    roomName: string;
    status: string;
  };
  participant?: {
    identity: string;
    name: string;
  };
}

/**
 * Interface for Gladia webhook events
 */
export interface GladiaWebhookEvent {
  id: string;
  status: string;
  result_url?: string;
  custom_metadata?: {
    studyId?: string;
    responseId?: string;
    videoFileName?: string;
  };
}

/**
 * Idempotency key generation utilities
 */
export class WebhookIdempotencyKeyGenerator {
  
  /**
   * Generate an idempotency key for a webhook event
   * 
   * The key is generated using a deterministic algorithm that ensures:
   * 1. Same event data always produces the same key
   * 2. Different events produce different keys
   * 3. Keys are collision-resistant
   * 4. Keys are reasonably short but secure
   * 
   * @param eventData - The webhook event data
   * @returns A unique, deterministic idempotency key
   */
  static generateKey(eventData: WebhookEventData): string {
    // Validate required fields
    if (!eventData.source || !eventData.eventType) {
      throw new Error('Event source and type are required for idempotency key generation');
    }

    // Create a consistent, normalized representation of the event
    const keyComponents = this.normalizeEventData(eventData);
    
    // Generate a deterministic hash
    const hash = createHash('sha256');
    hash.update(JSON.stringify(keyComponents));
    const hashDigest = hash.digest('hex');
    
    // Create a human-readable prefix for debugging
    const prefix = `${eventData.source}_${eventData.eventType}`;
    
    // Return a composite key: prefix + first 32 chars of hash
    // This provides uniqueness while maintaining readability
    return `${prefix}_${hashDigest.substring(0, 32)}`;
  }

  /**
   * Generate an idempotency key specifically for LiveKit webhook events
   * 
   * @param event - The LiveKit webhook event
   * @returns A unique idempotency key
   */
  static generateLiveKitKey(event: LiveKitWebhookEvent): string {
    const roomName = event.room?.name || event.egressInfo?.roomName || '';
    const { studyId, responseId } = this.parseRoomName(roomName);
    
    const eventData: WebhookEventData = {
      source: WebhookEventSource.LIVEKIT,
      eventType: event.event,
      eventId: event.id,
      roomName: roomName,
      egressId: event.egressInfo?.egressId,
      studyId: studyId,
      responseId: responseId,
      timestamp: event.createdAt,
      additionalData: {
        roomSid: event.room?.sid,
        egressStatus: event.egressInfo?.status,
        participantIdentity: event.participant?.identity
      }
    };

    return this.generateKey(eventData);
  }

  /**
   * Generate an idempotency key specifically for Gladia webhook events
   * 
   * @param event - The Gladia webhook event
   * @returns A unique idempotency key
   */
  static generateGladiaKey(event: GladiaWebhookEvent): string {
    const eventData: WebhookEventData = {
      source: WebhookEventSource.GLADIA,
      eventType: `transcription_${event.status}`,
      eventId: event.id,
      studyId: event.custom_metadata?.studyId,
      responseId: event.custom_metadata?.responseId,
      additionalData: {
        resultUrl: event.result_url,
        videoFileName: event.custom_metadata?.videoFileName
      }
    };

    return this.generateKey(eventData);
  }

  /**
   * Generate an idempotency key for generic webhook events
   * 
   * @param source - The webhook source
   * @param eventType - The event type
   * @param eventId - The event ID (optional)
   * @param additionalData - Additional data for key generation
   * @returns A unique idempotency key
   */
  static generateGenericKey(
    source: WebhookEventSource,
    eventType: string,
    eventId?: string,
    additionalData?: Record<string, any>
  ): string {
    const eventData: WebhookEventData = {
      source,
      eventType,
      eventId,
      additionalData
    };

    return this.generateKey(eventData);
  }

  /**
   * Parse room name to extract study ID and response ID
   * Expected format: "studyId_{studyId}_responseId_{responseId}"
   * 
   * @param roomName - The room name from LiveKit
   * @returns Object containing studyId and responseId
   */
  private static parseRoomName(roomName: string): { studyId?: string; responseId?: string } {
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
   * Normalize event data for consistent key generation
   * 
   * @param eventData - The webhook event data
   * @returns Normalized data structure
   */
  private static normalizeEventData(eventData: WebhookEventData): any {
    // Create a consistent structure for hashing
    const normalized = {
      source: eventData.source,
      eventType: eventData.eventType,
      eventId: eventData.eventId || null,
      roomName: eventData.roomName || null,
      egressId: eventData.egressId || null,
      studyId: eventData.studyId || null,
      responseId: eventData.responseId || null,
      timestamp: eventData.timestamp || null,
      additionalData: this.sortObjectRecursively(eventData.additionalData || {})
    };

    return normalized;
  }

  /**
   * Sort an object recursively for consistent hashing
   * 
   * @param obj - The object to sort
   * @returns Sorted object
   */
  private static sortObjectRecursively(obj: any): any {
    if (obj === null || typeof obj !== 'object') {
      return obj;
    }

    if (Array.isArray(obj)) {
      return obj.map(item => this.sortObjectRecursively(item));
    }

    const sorted: any = {};
    Object.keys(obj).sort().forEach(key => {
      sorted[key] = this.sortObjectRecursively(obj[key]);
    });

    return sorted;
  }

  /**
   * Validate an idempotency key format
   * 
   * @param key - The idempotency key to validate
   * @returns True if the key is valid
   */
  static validateKey(key: string): boolean {
    // Expected format: source_eventType_hash32
    const pattern = /^[a-z]+_[a-zA-Z0-9_]+_[a-f0-9]{32}$/;
    return pattern.test(key);
  }

  /**
   * Extract source and event type from an idempotency key
   * 
   * @param key - The idempotency key
   * @returns Object containing source and eventType
   */
  static parseKey(key: string): { source?: string; eventType?: string } {
    const parts = key.split('_');
    if (parts.length < 3) {
      return { source: undefined, eventType: undefined };
    }

    const source = parts[0];
    const eventType = parts.slice(1, -1).join('_');
    
    return { source, eventType };
  }

  /**
   * Generate a test key for debugging purposes
   * 
   * @param source - The webhook source
   * @param eventType - The event type
   * @param testData - Test data
   * @returns A test idempotency key
   */
  static generateTestKey(
    source: WebhookEventSource,
    eventType: string,
    testData: Record<string, any> = {}
  ): string {
    const eventData: WebhookEventData = {
      source,
      eventType,
      eventId: 'test-event-id',
      timestamp: Date.now(),
      additionalData: testData
    };

    return this.generateKey(eventData);
  }
}

/**
 * Edge cases and error handling for idempotency key generation
 */
export class WebhookIdempotencyKeyError extends Error {
  constructor(message: string, public readonly eventData?: WebhookEventData) {
    super(message);
    this.name = 'WebhookIdempotencyKeyError';
  }
}

/**
 * Utility functions for testing and debugging
 */
export class WebhookIdempotencyKeyUtils {
  
  /**
   * Generate multiple keys for the same event to test consistency
   * 
   * @param eventData - The webhook event data
   * @param iterations - Number of keys to generate
   * @returns Array of generated keys (should all be identical)
   */
  static testConsistency(eventData: WebhookEventData, iterations: number = 10): string[] {
    const keys: string[] = [];
    for (let i = 0; i < iterations; i++) {
      keys.push(WebhookIdempotencyKeyGenerator.generateKey(eventData));
    }
    return keys;
  }

  /**
   * Generate keys for slightly different events to test uniqueness
   * 
   * @param baseEventData - Base event data
   * @returns Array of different keys
   */
  static testUniqueness(baseEventData: WebhookEventData): string[] {
    const variations = [
      { ...baseEventData },
      { ...baseEventData, eventId: 'different-id' },
      { ...baseEventData, eventType: 'different-type' },
      { ...baseEventData, timestamp: (baseEventData.timestamp || 0) + 1 },
      { ...baseEventData, additionalData: { ...baseEventData.additionalData, extra: 'data' } }
    ];

    return variations.map(data => WebhookIdempotencyKeyGenerator.generateKey(data));
  }

  /**
   * Benchmark key generation performance
   * 
   * @param eventData - The webhook event data
   * @param iterations - Number of iterations
   * @returns Performance metrics
   */
  static benchmarkKeyGeneration(eventData: WebhookEventData, iterations: number = 1000): {
    totalTimeMs: number;
    averageTimeMs: number;
    keysPerSecond: number;
  } {
    const startTime = Date.now();
    
    for (let i = 0; i < iterations; i++) {
      WebhookIdempotencyKeyGenerator.generateKey(eventData);
    }
    
    const endTime = Date.now();
    const totalTimeMs = endTime - startTime;
    const averageTimeMs = totalTimeMs / iterations;
    const keysPerSecond = 1000 / averageTimeMs;
    
    return {
      totalTimeMs,
      averageTimeMs,
      keysPerSecond
    };
  }
}

export default WebhookIdempotencyKeyGenerator;