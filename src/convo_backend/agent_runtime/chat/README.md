# Chat Interview Runtime

## Overview

The **Chat Interview Runtime** provides a text-based alternative to Convo’s voice interview system.

Instead of running the interview through the realtime voice pipeline, this runtime executes the interview through a **ChatGPT-style conversational interface** where participants type responses and the AI interviewer replies with questions and follow-ups.

The runtime reuses the **existing interview intelligence layer**:

- sentiment analysis
- branching logic
- memory accumulation
- semantic question matching (Smart Skip)

but replaces the **voice transport layer** with a **text chat session loop**.

This allows interviews to run in:

- classrooms
- workshops
- conferences
- live demos
- mobile environments

where voice interviews are impractical.

---

# High Level Architecture

```
Frontend Chat UI
       │
       │ HTTP API
       ▼
API Route Layer
(chat_interviews.py)
       │
       ▼
ChatInterviewService
(service.py)
       │
       ▼
ChatInterviewSession
(session.py)
       │
       ├── Prompt builder
       ├── LLM text generation
       ├── Semantic matcher
       ├── Interview orchestrator
       │
       ▼
Interview Engines
(sentiment / branching / memory)
       │
       ▼
InterviewContext
(shared engine state)
```

---

# Folder Structure

```
agent_runtime/chat/
│
├── __init__.py
├── README.md
│
├── models.py
├── llm.py
├── matcher.py
├── session.py
├── service.py
│
└── tests/
```

---

# Core Components

## 1. ChatInterviewSession

File:

```
session.py
```

This is the **core runtime object for one interview session**.

It manages:

- interview state
- conversation history
- interaction with engines
- question progression
- Smart Skip detection
- follow-up logic
- LLM response generation

### Constructor

```
ChatInterviewSession(
    session_id: str,
    participant_id: str,
    participant_language: str | None
)
```

### Main Responsibilities

- load study configuration
- initialize interview engines
- build interview prompt
- maintain chat message history
- run the interview turn loop

### Important Methods

#### initialize()

Loads all runtime dependencies:

- study
- questions
- agent config
- participant language
- matcher
- interview engines

Builds the base prompt:

```
create_interview_guide(...)
+ get_chat_mode_suffix(...)
```

Initializes the orchestrator and matcher.

---

#### start()

Begins the interview.

Behavior:

1. determine first question
2. generate greeting
3. send first question

Returns:

```
ChatTurnResponse
```

---

#### submit_user_message(text)

Handles a participant message.

Flow:

1. store participant message
2. run interview engines
3. Smart Skip detection
4. follow-up vs next question decision
5. generate assistant reply

Returns:

```
ChatTurnResponse
```

---

#### close()

Cleanly shuts down the session:

- stop engines
- close matcher
- mark session closed

---

# Chat Message Models

File:

```
models.py
```

Defines transport models used by the API and frontend.

---

## ChatMessage

Represents a message in the chat conversation.

Fields:

```
role: str
content: str
timestamp: float
meta: dict
```

Roles:

```
assistant
participant
system
```

Example:

```
{
  "role": "assistant",
  "content": "What was the most frustrating part of that experience?",
  "timestamp": 1710000000.0
}
```

---

## ChatSessionState

Frontend-safe interview state snapshot.

Fields:

```
session_id
participant_id
status
current_question_index
total_questions
questions_asked
questions_completed
questions_skipped
dynamic_question_count
```

This is used by the UI to display interview progress.

---

## ChatTurnResponse

Returned after every participant message.

Fields:

```
assistant_message
state
interview_completed
typing_hint_ms
```

Example response:

```
{
  "assistant_message": {...},
  "state": {...},
  "interview_completed": false,
  "typing_hint_ms": 900
}
```

---

# LLM Integration

File:

```
llm.py
```

Provides a **thin adapter for OpenAI chat completions**.

### build_llm_history()

Converts internal messages to OpenAI format.

Mapping:

```
participant → user
assistant → assistant
```

---

### generate_assistant_reply()

Generates assistant responses.

Default configuration:

```
model: gpt-4o-mini
temperature: 0.3
max_tokens: 300
```

Environment override:

```
CHAT_INTERVIEW_MODEL
```

---

# Runtime Flags

## Disable Follow-Ups For Demo Mode

Environment variable:

```
CHAT_DISABLE_FOLLOWUPS
```

Expected values:

- `true` disables follow-up questions entirely
- unset or `false` preserves the current follow-up behavior

Use case:

- demo mode, where Convo should move directly between primary questions without asking follow-ups

Notes:

- this is enforced in backend runtime decision logic, not just prompts
- when enabled, later question transitions use a fixed backend message followed by the exact next primary question text
- restart the backend service after changing the env var

---

# Semantic Matching

File:

```
matcher.py
```

Wrapper around the semantic matcher system.

Purpose:

- keep matcher internals out of session logic
- simplify Smart Skip integration

Functions:

### initialize_chat_matcher()

Creates a matcher using:

```
get_semantic_matcher_enhanced_async()
```

---

### detect_preanswered_questions()

Detects if the participant already answered future questions.

This powers **Smart Skip**.

---

### register_dynamic_question()

Registers branching follow-up questions so Smart Skip continues working.

---

# Session Registry

File:

```
service.py
```

The **ChatInterviewService** manages all active sessions.

It provides a simple interface used by the API layer.

Internal state:

```
_sessions: dict[str, ChatInterviewSession]
_lock: asyncio.Lock
```

---

### start_session()

Creates and initializes a new session.

Flow:

```
generate session ID
create ChatInterviewSession
initialize session
start interview
store in registry
return first response
```

---

### submit_message()

Delegates participant message processing to the session.

---

### get_session_state()

Returns frontend state snapshot.

Useful for page reload recovery.

---

### get_session_messages()

Returns full conversation history.

---

### close_session()

Terminates a session and frees resources.

---

# Interview Engines

The chat runtime reuses the existing engine system:

```
SentimentEngine
BranchingEngine
InterviewMemoryEngine
```

These engines operate on the shared:

```
InterviewContext
```

This ensures the chat system produces the same research insights as the voice system.

---

# Prompt Generation

The interview instructions are generated using:

```
create_interview_guide()
```

Then extended with:

```
get_chat_mode_suffix()
```

This ensures the interviewer behaves correctly in text mode:

- concise responses
- one question at a time
- no audio references

---

# API Layer

HTTP routes are implemented outside this folder.

Recommended location:

```
src/convo_backend/api/routes/chat_interviews.py
```

Endpoints:

---

## Start Interview

```
POST /chat-interviews/start
```

Request:

```
{
  "participant_id": "...",
  "language": "en"
}
```

Response:

```
{
  "session_id": "...",
  "assistant_message": {...},
  "state": {...},
  "interview_completed": false
}
```

---

## Send Message

```
POST /chat-interviews/{session_id}/messages
```

Request:

```
{
  "text": "I used it last week..."
}
```

Response:

```
ChatTurnResponse
```

---

## Get Session

```
GET /chat-interviews/{session_id}
```

Returns:

```
{
  "session_id": "...",
  "messages": [...],
  "state": {...}
}
```

---

## Close Session

Optional endpoint.

```
POST /chat-interviews/{session_id}/close
```

---

# Session Lifecycle

```
start_session
      │
      ▼
ChatInterviewSession.initialize()
      │
      ▼
ChatInterviewSession.start()
      │
      ▼
Participant message
      │
submit_user_message()
      │
      ▼
Engine processing
      │
      ▼
Smart Skip detection
      │
      ▼
Follow-up or next question
      │
      ▼
LLM generates response
      │
      ▼
Return ChatTurnResponse
```

---

# Smart Skip

Smart Skip prevents redundant questions.

Example:

Participant answers:

```
"I used the app last week and the booking process was confusing."
```

If question 4 is:

```
"What part of the booking process was confusing?"
```

The matcher detects this and marks it skipped.

The LLM receives instructions not to ask it again.

---

# Dynamic Questions

Branching rules may insert new questions.

When this happens:

```
register_dynamic_question()
```

updates the matcher so Smart Skip still works.

---

# Error Handling

Typical error cases:

```
invalid participant ID
missing study configuration
session not found
session already closed
```

These are surfaced through the API layer.

---

# Testing

(Will be added later.)

Tests will live in:

```
agent_runtime/chat/tests/
```

---
