# Frontend Configuration for Local Agent

To make your frontend prioritize the local agent during development, you need to:

## 1. Set Room Metadata

When creating a LiveKit room from your frontend, include metadata to identify local requests:

```typescript
// In your frontend code where you create/join a room
const room = new Room({
  // ... other options
});

// When connecting in development mode
if (process.env.NODE_ENV === 'development' || window.location.hostname === 'localhost') {
  await room.connect(wsURL, token, {
    metadata: JSON.stringify({
      local_agent: true,
      source: 'localhost-frontend',
      timestamp: new Date().toISOString()
    })
  });
} else {
  // Production connection without local flag
  await room.connect(wsURL, token);
}
```

## 2. Environment-based Agent URL

Create a `.env.local` file in your frontend:

```env
# Frontend .env.local
NEXT_PUBLIC_AGENT_URL=http://localhost:8080
NEXT_PUBLIC_USE_LOCAL_AGENT=true
```

## 3. Running the Local Agent

### Flexible Mode (Default - Accepts Both Local and Production)
```bash
python agent_local.py
```

### Strict Mode (Only Local Requests)
```bash
python agent_local.py --strict
```

### With Specific Embeddings
```bash
# Use local embeddings (no API costs)
python agent_local.py --embeddings local

# Use OpenAI embeddings even in local dev
python agent_local.py --embeddings openai
```

## 4. How It Works

1. **Flexible Mode (Default)**: 
   - Accepts all requests
   - Logs whether request is local or production
   - Useful when testing production scenarios locally

2. **Strict Mode**: 
   - Only accepts requests with `local_agent: true` in metadata
   - Rejects production requests
   - Ensures complete isolation during development

## 5. Debugging

The local agent will log the source of each request:
- 🏠 LOCAL request from localhost-frontend
- 🌍 PRODUCTION request

This helps you verify that your frontend is correctly routing to the local agent.

## 6. Benefits

- **Cost Savings**: Use local embeddings during development
- **Faster Iteration**: No deployment needed for agent changes
- **Production Testing**: Can still test with production data when needed
- **Clear Separation**: Know exactly which agent is handling your requests