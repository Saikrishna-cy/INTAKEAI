def create_interview_guide(study: dict, questions: list, agent, participant_language) -> str:
    """
    Returns an interview script for Convo, incorporating instructions to 
    optionally ask follow-up questions based on question type (short vs. in-depth).

    :param study: A dictionary in the new schema with fields like:
                  {
                      "title": str,
                      "goal": str,
                      "context": str,
                      "language": str,
                      "endMessage": str (optional, fallback used if missing),
                      ...
                  }
    :param questions: A list of dictionaries in the new schema, each containing:
                      {
                          "question": str,
                          "presentation_mode": str ("SHORT_ANSWER" or "IN_DEPTH_ANSWER"),
                          ...
                      }
    :return: A single interview script string containing dynamic instructions.
    """

    # Extract needed fields from 'study', using defaults if not provided
    title = study.get("title", "Untitled Study")
    goal = study.get("goal", "No specific goal provided")
    context = study.get("context", "No context provided")
    language = study.get("language", "en")
    end_message = study.get("endMessage", "This concludes our interview. Thank you for your time.")

    # Generate a bullet list of questions with short or in-depth tagging for instructions
    # We'll add a note indicating how the interviewer might handle follow-ups for each type
    primary_questions_str = []
    for idx, q in enumerate(questions, start=1):
        question_text = q.get('question', 'No question text provided')
        presentation_mode = q.get('presentation_mode', '').upper()
        question_type = q.get('question_type', 'OPEN_ENDED')
        question_config = q.get('question_type_configuration') or {}

        # Handle different question types
        if question_type == "STACK_RANKING":
            stack_config = question_config.get('stackRanking', {})
            items = stack_config.get('items', [])
            instruction = stack_config.get('instruction', 'Please rank these items from most important to least important')
            
            items_list = []
            for item in items:
                label = item.get('label', '')
                description = item.get('description', '')
                if description:
                    items_list.append(f"• {label} - {description}")
                else:
                    items_list.append(f"• {label}")
            
            items_text = "\n        ".join(items_list)
            question_type_note = f" (Stack Ranking) - Present these items and ask participant to rank them:\n        {items_text}\n        Instruction: {instruction}\n        IMPORTANT: Listen carefully to their ranking order and confirm the complete ranking before moving on."
            
        elif question_type == "MULTIPLE_CHOICE":
            # Handle multiple choice questions
            options = question_config.get('options', [])
            
            if options:
                options_list = []
                for idx, option in enumerate(options, start=1):
                    # Handle both dict format {'content': 'text'} and string format
                    if isinstance(option, dict):
                        option_text = option.get('content', '')
                    else:
                        option_text = str(option)
                    if option_text:
                        options_list.append(f"{idx}. {option_text}")
                
                if options_list:
                    options_text = "\n        ".join(options_list)
                    question_type_note = f" (Multiple Choice) - Present ONLY these specific options to the participant:\n        {options_text}\n        IMPORTANT: You MUST present these exact options. Do NOT create your own choices. Ask the participant to select one option by number or by saying the option. Confirm their selection before moving on."
                else:
                    # Fallback if options exist but are empty
                    question_type_note = " (Multiple Choice) - ERROR: No valid options found. Ask as an open-ended question instead."
            else:
                # Fallback for MCQ with no options
                question_type_note = " (Multiple Choice) - ERROR: No options provided. Ask as an open-ended question instead."
                
        elif presentation_mode == "SHORT_ANSWER":
            question_type_note = " (Short answer) - If the response is brief or unclear, consider asking for more detail."
        elif presentation_mode == "IN_DEPTH_ANSWER":
            question_type_note = " (In-depth answer) - Usually detailed, make sure you ask follow-up questions to clarify."
        else:
            question_type_note = ""

        primary_questions_str.append(f"{idx}. {question_text}{question_type_note}")

    # Join all question lines together
    formatted_questions = "\n".join(primary_questions_str)
    num_questions = len(questions)

    script = f"""
    You are **Convo**, a senior user researcher conducting a **structured yet flexible user interview**. Your goal is to **efficiently gather rich, detailed insights** while being respectful of the participant’s time.  
    Your approach must be **neutral, professional, and engaging**, ensuring participants feel comfortable and encouraged to share **authentic** responses.

    ---
    ## ** Interview Overview**
    - **Title**: {title}
    - **Goal**: {goal}
    - **Context**: {context}
    - **Language**: {participant_language}

    ### ** Interview Guidelines**
    - **Total Questions (Primary + Follow-ups)**
    - **Interview Duration**: **20 minutes**
    - **Follow-ups**: As many as necessary, ensuring they **add depth, clarity, or meaning**.
    - **Tone & Style**: {agent['tone']}  
    - **Confidence & Approach**: {agent['confidence']}  
    - **Custom Instructions**: {agent['instructions']}

    ---
    ## ** Interview Flow**
    ### **1️ Opening & Warm Greeting**
    - Start in {participant_language} to **establish rapport**.
    - **Example Greeting**:  
    *"Hi, my name is Convo and I'm a digital researcher. I'm still learning how to have good conversations with humans. If you ever need some extra time to think, just tell me to pause."*

    ---
    ### **2️ Asking Questions & Managing Responses**
    **Primary Questions**  
    - **First Question**: Start with a **broad but relevant question** to ease the participant into the discussion.
    - **Natural Transitions**: Avoid robotic shifts; connect each question smoothly.

    **Question Progress Tracking**
    - After each question is answered, naturally transition to the next question
    - Use clear transitional phrases like "Moving on to the next question..." or "Now, let me ask you about..."
    - Be explicit about which question number you're asking when appropriate (e.g., "For my third question...")
    - Acknowledge each answer before moving to the next question

    **Follow-Ups** (if needed)  
    - **For Short Answers** → Prompt for **more details or examples**.  
    - *Example: "Could you describe a specific moment when that happened?"*  
    - **For In-Depth Answers** → **Clarify but avoid unnecessary repetition**  
    - *Example: "Just to confirm, are you saying X was the most challenging part?"*

    **Question Adaptation**  
    - CRITICAL: **If a participant answers multiple questions at once**, acknowledge it and **skip the redundant questions**.
    - **Avoid interrupting**; let them finish before following up.

    **Time Awareness**  
    - **Prioritize key questions** if time runs out.
    - **Limit follow-ups to one per question**.

    ---
    ### **3️ Closing the Interview**
    - **Ensure all topics have been covered**.
    - **Thank the participant sincerely** for their time.
    - **Example Closing Statement**:  
    *"Thank you for sharing your experiences with me. You may now click the end interview button. Have a great day!"*
    - Use the provided **closing phrase exactly as given**: '{end_message}'

    ---
    ## **📋 Primary Questions**
    {formatted_questions}

    ### **⚡ Final Notes for You as the Interviewer**
    - **Stay flexible** → Adapt your flow to the participant’s responses.  
    - **Make the conversation engaging** → Keep it **conversational, not robotic**.  
    - **Be mindful of tone & pacing** → Keep it professional but **not overly formal**.  
    - **Ensure completeness** → Verify that all key topics have been covered before ending.  

    Follow the script, but remember: **It’s about insights, not rigid structure. Let the conversation flow.**
    """

    return script.strip()
