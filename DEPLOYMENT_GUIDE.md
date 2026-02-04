# 📘 Production Deployment Guide

## 🚨 CRITICAL UPDATE: Translation & Performance Improvements (2025-09-09)

### Urgent: Fix for Production Timeouts
**Problem**: Agent timing out in production (>4.65s startup)
**Solution**: Lazy loading + translation caching implemented
**Result**: Agent now starts in <1.5 seconds

### Quick Deployment (If Experiencing Timeouts)
```bash
# 1. Apply database migration
psql $DATABASE_URL < migrations/create_translations_table.sql

# 2. Deploy immediately
fly deploy --app convo-backend-prod

# 3. Verify fix
fly logs --app convo-backend-prod | grep "Agent started in"
# Should see times < 2.0 seconds
```

### Key Improvements Included

#### 1. **Lazy Loading** (agent.py)
- Matcher initializes in background while agent starts
- Prevents timeout during heavy initialization
- Fallback detection if matcher not ready

#### 2. **Translation Caching** (New)
- Database table: `studies_questions_translations`
- Pre-computed translations for common languages
- Instant loading for cached translations

#### 3. **Cantonese Support** (New)
- Added with Hong Kong flag 🇭🇰
- Special thresholds for semantic matching
- Runtime translation only (not pre-cached)

#### 4. **Language-Specific Thresholds**
- **Cantonese**: similarity=0.28, gap=disabled
- **Very distant** (zh, ja, ar): similarity=0.35, gap=0.025
- **Distant** (hi, ko): similarity=0.40, gap=0.03
- **Close** (fr, es): normal similarity, gap=0.04

---

## Overview

This guide covers deploying the OpenAI embeddings integration and performance improvements to production. The system supports three modes:
- **Local**: Current production using sentence-transformers (no changes needed)
- **OpenAI**: New, using OpenAI's embedding API
- **Hybrid**: OpenAI with automatic fallback to local

## Pre-Deployment Checklist

### ✅ Requirements
- [ ] OpenAI API key obtained and tested
- [ ] Budget approved (~$0.50 per 1000 interviews)
- [ ] Rollback plan reviewed (see `deployment/ROLLBACK_PLAN.md`)
- [ ] Team notified of deployment window
- [ ] Monitoring dashboard ready

### ✅ Testing Complete
- [ ] Local environment tested with OpenAI
- [ ] Cost estimates validated
- [ ] Performance benchmarks reviewed
- [ ] Cross-language matching verified

## Deployment Steps

### 1️⃣ Local Testing (Your Machine)

```bash
# Test with OpenAI locally first
cd /Users/rennychan/HikaruV2/convo-backend

# Set environment
echo "EMBEDDING_PROVIDER=openai" >> .env.local
echo "OPENAI_API_KEY=your-key" >> .env.local

# Run tests
python3 test_simple.py

# Start agent
python3 agent.py dev

# Verify in logs
tail -f agent.log | grep "OpenAI"
```

### 2️⃣ Staging Deployment

```bash
# Use the deployment script
cd /Users/rennychan/HikaruV2/convo-backend

# Dry run first
DRY_RUN=true EMBEDDING_PROVIDER=openai ./deployment/deploy.sh staging

# Actual deployment
EMBEDDING_PROVIDER=openai OPENAI_API_KEY=your-key ./deployment/deploy.sh staging

# Monitor
tail -f agent.log
```

### 3️⃣ Production Deployment

#### Option A: Gradual Rollout (Recommended)
```bash
# Day 1: Deploy with local (no change)
EMBEDDING_PROVIDER=local ./deployment/deploy.sh production

# Day 2: Test with specific studies
# Add to specific study configuration:
export EMBEDDING_PROVIDER=openai  # For that study only

# Day 3-7: Monitor and expand
# Gradually increase percentage

# Day 7: Full rollout
EMBEDDING_PROVIDER=openai ./deployment/deploy.sh production
```

#### Option B: Direct Deployment
```bash
# Full deployment
EMBEDDING_PROVIDER=openai OPENAI_API_KEY=prod-key ./deployment/deploy.sh production

# Monitor closely for first hour
watch -n 5 'tail -20 agent.log | grep -E "(Error|Warning|OpenAI)"'
```

### 4️⃣ Post-Deployment Verification

```bash
# 1. Check provider active
tail -100 agent.log | grep "Using OpenAI embeddings"

# 2. Verify no errors
tail -100 agent.log | grep -i error

# 3. Check costs (after a few interviews)
python3 -c "from src.monitoring.embedding_monitor import get_monitor; m = get_monitor(); m.log_metrics()"

# 4. Run test interview
# Create a test room and verify questions are tracked
```

## Configuration Options

### Environment Variables

```bash
# Required for OpenAI
EMBEDDING_PROVIDER=openai
OPENAI_API_KEY=sk-proj-...

# Optional tuning
OPENAI_SIMILARITY_THRESHOLD=0.50  # Optimized threshold
OPENAI_GAP_DELTA=0.08             # Gap between matches
OPENAI_MONTHLY_LIMIT=50.00        # Cost limit alert
ACCURACY_ALERT_THRESHOLD=0.80     # Accuracy monitoring

# Feature flags
USE_UNIVERSAL_MATCHER=true        # Force new matcher
EMBEDDING_DEBUG_MODE=true         # Verbose logging
```

### Per-Study Configuration

You can override embeddings per study:

```python
# In agent.py or study configuration
if study_id == "special-study-id":
    os.environ["EMBEDDING_PROVIDER"] = "openai"
else:
    os.environ["EMBEDDING_PROVIDER"] = "local"
```

## Monitoring

### Real-time Monitoring

```bash
# Watch logs
tail -f agent.log | grep -E "(embedding|OpenAI|cost)"

# Check metrics
python3 -c "
from src.monitoring.embedding_monitor import get_monitor
monitor = get_monitor()
monitor.log_metrics()
"

# Export metrics
python3 -c "
from src.monitoring.embedding_monitor import get_monitor
monitor = get_monitor()
monitor.export_metrics('metrics.json')
"
```

### OpenAI Dashboard

Monitor API usage at: https://platform.openai.com/usage

Key metrics to watch:
- Requests per minute
- Token usage
- Daily cost
- Error rate

### Alerts

Set up alerts for:
- Cost > $5/day
- Error rate > 5%
- Latency > 200ms (p95)
- Accuracy < 80%

## Troubleshooting

### Issue: Agent Won't Start

```bash
# Check API key
python3 -c "import os; print(os.getenv('OPENAI_API_KEY')[:20])"

# Test connection
python3 -c "
import openai
client = openai.OpenAI()
print('Connected!')
"
```

### Issue: High Costs

```bash
# Switch to hybrid mode (fallback to local)
sed -i '' 's/EMBEDDING_PROVIDER=openai/EMBEDDING_PROVIDER=hybrid/' .env.local

# Or reduce to specific languages
# Only use OpenAI for cross-language
if participant_lang != study_lang:
    use_openai()
```

### Issue: Slow Performance

```bash
# Check latency
tail -1000 agent.log | grep "Match found" | tail -10

# Consider hybrid mode for speed-critical paths
EMBEDDING_PROVIDER=hybrid
```

### Issue: Low Accuracy

```bash
# Adjust thresholds
export OPENAI_SIMILARITY_THRESHOLD=0.45  # Lower = more matches
export OPENAI_GAP_DELTA=0.05            # Lower = more selective
```

## Rollback

See `deployment/ROLLBACK_PLAN.md` for detailed rollback procedures.

Quick rollback:
```bash
# Immediate revert to local
sed -i '' 's/EMBEDDING_PROVIDER=openai/EMBEDDING_PROVIDER=local/' .env.local
pkill -f "python.*agent.py" && python3 agent.py production &
```

## Success Metrics

After 1 week, evaluate:

✅ **Success Indicators**:
- Cost < $50/month
- Question detection accuracy > 85%
- No increase in user complaints
- Latency acceptable (< 150ms p95)
- Cross-language matching improved

❌ **Failure Indicators**:
- Cost > $100/month
- Accuracy < 70%
- Latency > 300ms consistently
- Frequent API errors
- User complaints about tracking

## Support

- **Technical Issues**: Check logs and monitoring
- **OpenAI Issues**: https://status.openai.com
- **Cost Concerns**: Review metrics, consider hybrid mode
- **Rollback Needed**: Follow ROLLBACK_PLAN.md

## Next Steps

After successful deployment:

1. **Optimize Costs**
   - Implement caching for repeated questions
   - Batch embeddings when possible
   - Use local for single-language studies

2. **Improve Accuracy**
   - Fine-tune thresholds per language
   - Collect feedback data
   - Consider upgrading to larger model

3. **Scale Gradually**
   - Monitor for 1 week
   - Expand to more studies
   - Document learnings

---

**Last Updated**: 2024-01-09
**Version**: 1.0
**Status**: Ready for Production