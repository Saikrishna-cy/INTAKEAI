#!/bin/bash

echo "=== Checking machine status ==="
fly status --all -a convo-backend

echo -e "\n=== Checking machine states ==="
fly machines list -a convo-backend

echo -e "\n=== Checking recent logs ==="
fly logs --no-tail -a convo-backend | tail -50

echo -e "\n=== Checking proxy logs for autostop events ==="
fly logs --no-tail -a convo-backend | grep -E "(autostop|excess capacity|auto_start)"

echo -e "\n=== Checking health checks ==="
fly checks list -a convo-backend

echo -e "\n=== Testing manual restart ==="
echo "Run: fly machine restart <machine-id> -a convo-backend"