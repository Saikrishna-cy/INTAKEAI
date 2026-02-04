# 🔄 Rollback Plan for OpenAI Embeddings

## Quick Rollback (< 1 minute)

If you need to immediately rollback to local embeddings:

```bash
# 1. Change provider in .env.local
sed -i '' 's/EMBEDDING_PROVIDER=openai/EMBEDDING_PROVIDER=local/' .env.local

# 2. Restart agent
pkill -f "python.*agent.py"
python3 agent.py dev &

# 3. Verify
tail -f agent.log | grep "preloaded enhanced semantic matcher"
```

## Rollback Triggers

Rollback immediately if you observe:

### 🚨 Critical Issues
- [ ] Agent crashes on startup
- [ ] No questions being detected (0% accuracy)
- [ ] API errors > 50% of requests
- [ ] Cost spike > $10 in one hour

### ⚠️ Warning Signs
- [ ] Accuracy drops below 70%
- [ ] Latency > 500ms consistently
- [ ] OpenAI API degradation
- [ ] Memory usage increasing

## Rollback Procedures

### Level 1: Configuration Rollback (Immediate)
```bash
# Use the automated rollback
cd /Users/rennychan/HikaruV2/convo-backend

# Find latest backup
ls -lt .env.local.backup.* | head -1

# Restore it
cp .env.local.backup.TIMESTAMP .env.local

# Restart
pkill -f "python.*agent.py" && python3 agent.py dev &
```

### Level 2: Code Rollback (5 minutes)
```bash
# If code changes caused issues
git stash  # Save current changes
git checkout main  # or last known good commit
python3 agent.py dev &
```

### Level 3: Full System Restore (10 minutes)
```bash
# Complete restoration
cd /Users/rennychan/HikaruV2/convo-backend

# 1. Restore configuration
cp .env.local.backup.* .env.local

# 2. Restore code
git checkout LAST_KNOWN_GOOD_COMMIT

# 3. Clear caches
rm -rf __pycache__ src/__pycache__ src/*/__pycache__

# 4. Restart everything
pkill -f "python.*agent.py"
python3 agent.py dev &
```

## Verification After Rollback

### 1. Check Agent Started
```bash
ps aux | grep "python.*agent.py"
```

### 2. Verify Local Provider Active
```bash
tail -n 100 agent.log | grep "preloaded enhanced semantic matcher"
# Should see: "Successfully preloaded enhanced semantic matcher model"
```

### 3. Test Question Matching
Run a test interview and verify questions are being detected

### 4. Monitor Logs
```bash
tail -f agent.log
# Should NOT see any OpenAI references
```

## Rollback Communication

### Internal Team
```
Subject: Embedding Provider Rollback - [SEVERITY]

We've rolled back from OpenAI to local embeddings due to [ISSUE].

Impact: [DESCRIPTION]
Duration: [TIME]
Status: Resolved - using local embeddings

No action required. Monitoring continues.
```

### If User-Facing Impact
```
We've temporarily reverted a backend optimization to ensure stability.
The system is fully operational. You may notice slightly different
question detection behavior for the next few minutes.
```

## Post-Rollback Actions

1. **Investigate Root Cause**
   - Check OpenAI API status: https://status.openai.com
   - Review error logs
   - Check cost/usage metrics

2. **Fix Issues**
   - Address the specific failure
   - Add tests for the failure case
   - Update monitoring

3. **Plan Re-deployment**
   - Schedule during low traffic
   - Have team member on standby
   - Prepare improved rollback plan

## Rollback Decision Tree

```
Issue Detected
    ↓
Is agent crashing? → YES → Level 1 Rollback
    ↓ NO
Is accuracy < 50%? → YES → Level 1 Rollback
    ↓ NO
Are API errors > 30%? → YES → Level 1 Rollback
    ↓ NO
Is it code-related? → YES → Level 2 Rollback
    ↓ NO
Multiple issues? → YES → Level 3 Rollback
    ↓ NO
Monitor & Investigate
```

## Emergency Contacts

- OpenAI Support: https://help.openai.com
- OpenAI Status: https://status.openai.com
- Team Slack: #backend-alerts

## Rollback Testing

Test the rollback procedure monthly:
1. Switch to OpenAI
2. Trigger rollback
3. Verify local embeddings work
4. Document any issues

Last tested: [DATE]
Next test due: [DATE]