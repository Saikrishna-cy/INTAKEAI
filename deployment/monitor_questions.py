#!/usr/bin/env python3
"""
Real-time monitoring script for question detection in production.
Connects to Fly.io logs and analyzes question tracking performance.
"""

import subprocess
import re
import json
import time
from datetime import datetime
from collections import defaultdict
from typing import Dict, List, Optional
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Color codes for terminal output
RED = '\033[91m'
GREEN = '\033[92m'
YELLOW = '\033[93m'
BLUE = '\033[94m'
MAGENTA = '\033[95m'
CYAN = '\033[96m'
WHITE = '\033[97m'
RESET = '\033[0m'
BOLD = '\033[1m'


class QuestionMonitor:
    """Monitor question detection in production logs."""
    
    def __init__(self):
        self.sessions = defaultdict(dict)
        self.question_detections = defaultdict(list)
        self.errors = []
        self.start_time = datetime.now()
        
    def parse_log_line(self, line: str) -> Optional[Dict]:
        """Parse a log line for relevant information."""
        # Check for question detection attempts
        if "Checking if agent asked expected question" in line:
            match = re.search(r"Session: (\S+)", line)
            if match:
                session_id = match.group(1)
                return {
                    "type": "question_check",
                    "session": session_id,
                    "line": line
                }
        
        # Check for successful matches
        if "Match found" in line or "Question matched" in line:
            match = re.search(r"Session: (\S+).*similarity: ([\d.]+)", line, re.IGNORECASE)
            if match:
                return {
                    "type": "match_found",
                    "session": match.group(1),
                    "similarity": float(match.group(2)),
                    "line": line
                }
        
        # Check for OpenAI embedding confirmations
        if "Using OpenAI embeddings" in line:
            return {
                "type": "openai_active",
                "line": line
            }
        
        # Check for errors
        if "Error" in line or "error" in line:
            if "get_similarity_scores_for_indices" in line:
                return {
                    "type": "critical_error",
                    "error": "Method not found error - agent.py fix needed!",
                    "line": line
                }
            return {
                "type": "error",
                "line": line
            }
        
        # Check for language info
        if "participant_language" in line or "study_language" in line:
            return {
                "type": "language_info",
                "line": line
            }
        
        return None
    
    def print_status(self):
        """Print current monitoring status."""
        os.system('clear' if os.name == 'posix' else 'cls')
        
        print(f"{BOLD}{CYAN}🔍 Question Detection Monitor{RESET}")
        print(f"{CYAN}{'='*60}{RESET}")
        print(f"Started: {self.start_time.strftime('%Y-%m-%d %H:%M:%S')}")
        print(f"Runtime: {datetime.now() - self.start_time}")
        print()
        
        # Summary stats
        total_sessions = len(self.sessions)
        sessions_with_detections = sum(1 for s in self.sessions.values() if s.get('detections', 0) > 0)
        
        print(f"{BOLD}📊 Summary:{RESET}")
        print(f"  Total Sessions: {total_sessions}")
        print(f"  Sessions with Detections: {GREEN}{sessions_with_detections}{RESET}")
        print(f"  Total Errors: {RED if self.errors else WHITE}{len(self.errors)}{RESET}")
        print()
        
        # Active sessions
        if self.sessions:
            print(f"{BOLD}🎯 Active Sessions:{RESET}")
            for session_id, data in list(self.sessions.items())[-5:]:  # Show last 5
                detections = data.get('detections', 0)
                checks = data.get('checks', 0)
                last_similarity = data.get('last_similarity', 0)
                languages = data.get('languages', 'unknown')
                
                status_color = GREEN if detections > 0 else YELLOW
                print(f"  {session_id[:8]}... {languages}")
                print(f"    Checks: {checks} | Detections: {status_color}{detections}{RESET}")
                if last_similarity > 0:
                    sim_color = GREEN if last_similarity > 0.5 else YELLOW if last_similarity > 0.4 else RED
                    print(f"    Last Similarity: {sim_color}{last_similarity:.3f}{RESET}")
            print()
        
        # Recent errors
        if self.errors:
            print(f"{BOLD}{RED}⚠️  Recent Errors:{RESET}")
            for error in self.errors[-3:]:  # Show last 3 errors
                print(f"  {RED}{error}{RESET}")
            print()
        
        # Critical alerts
        critical_errors = [e for e in self.errors if "Method not found" in e]
        if critical_errors:
            print(f"{BOLD}{RED}🚨 CRITICAL ALERT:{RESET}")
            print(f"{RED}  The agent.py fix is not deployed!{RESET}")
            print(f"{RED}  Method 'get_similarity_scores_for_indices' is still being called{RESET}")
            print()
    
    def monitor_logs(self, app_name: str = "convo-backend"):
        """Monitor Fly.io logs in real-time."""
        print(f"{YELLOW}Connecting to Fly.io logs...{RESET}")
        
        try:
            # Start tailing logs
            process = subprocess.Popen(
                ["fly", "logs", "--app", app_name],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                universal_newlines=True,
                bufsize=1
            )
            
            print(f"{GREEN}Connected! Monitoring logs...{RESET}\n")
            
            # Process logs line by line
            for line in process.stdout:
                parsed = self.parse_log_line(line)
                
                if parsed:
                    if parsed["type"] == "question_check":
                        session = parsed["session"]
                        self.sessions[session]["checks"] = self.sessions[session].get("checks", 0) + 1
                        
                    elif parsed["type"] == "match_found":
                        session = parsed["session"]
                        self.sessions[session]["detections"] = self.sessions[session].get("detections", 0) + 1
                        self.sessions[session]["last_similarity"] = parsed["similarity"]
                        
                    elif parsed["type"] == "critical_error":
                        self.errors.append(parsed["error"])
                        
                    elif parsed["type"] == "error":
                        if "get_similarity_scores" in parsed["line"]:
                            self.errors.append("Method error detected")
                            
                    elif parsed["type"] == "language_info":
                        # Extract language info if possible
                        if "participant_language" in parsed["line"]:
                            match = re.search(r"participant_language['\"]:\s*['\"](\w+)", parsed["line"])
                            if match:
                                for session in self.sessions:
                                    if session in parsed["line"]:
                                        self.sessions[session]["languages"] = f"Participant: {match.group(1)}"
                    
                    elif parsed["type"] == "openai_active":
                        print(f"{GREEN}✓ OpenAI embeddings confirmed active{RESET}")
                    
                    # Update display
                    self.print_status()
                    
        except KeyboardInterrupt:
            print(f"\n{YELLOW}Monitoring stopped by user{RESET}")
        except Exception as e:
            print(f"{RED}Error: {e}{RESET}")
            print(f"{YELLOW}Make sure you're logged into Fly.io: fly auth login{RESET}")


def main():
    """Main monitoring function."""
    monitor = QuestionMonitor()
    
    print(f"{BOLD}{CYAN}Question Detection Monitor for Convo Backend{RESET}")
    print(f"{CYAN}{'='*60}{RESET}")
    print(f"This tool monitors question detection in real-time")
    print(f"Press Ctrl+C to stop monitoring\n")
    
    # Check if fly CLI is available
    try:
        subprocess.run(["fly", "--version"], capture_output=True, check=True)
    except:
        print(f"{RED}Error: Fly CLI not found{RESET}")
        print(f"Install it from: https://fly.io/docs/hands-on/install-flyctl/")
        return 1
    
    # Start monitoring
    monitor.monitor_logs()
    
    # Print final summary
    print(f"\n{BOLD}Final Summary:{RESET}")
    monitor.print_status()
    
    return 0


if __name__ == "__main__":
    sys.exit(main())