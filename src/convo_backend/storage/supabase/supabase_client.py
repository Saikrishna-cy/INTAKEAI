import os
from dotenv import load_dotenv
from supabase import create_client
import logging

logger = logging.getLogger("convo-supabase-worker")

def fetch_study_and_questions(participant_id):
    # Initialize Supabase client with service role key
    url = os.getenv("SUPABASE_URL")
    service_role_key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    supabase_client = create_client(url, service_role_key)

    # Fetch study_id from studies_participant_responses table
    response = supabase_client.table("studies_participant_responses").select("study_id,language").eq("id", participant_id).execute()
    print(response)
    study_id = response.data[0]['study_id'] if response.data else None
    participant_language = response.data[0]['language'] if response.data else None
    logger.info(f"Fetched participant {participant_id} - language: {participant_language}, study_id: {study_id}")

    if not study_id:
        logger.error(f"Study ID not found for participant id {participant_id}")
        return None, None, None, None

    # Fetch study by id
    study_response = supabase_client.table("studies").select("*").eq("id", study_id).execute()
    study = study_response.data[0] if study_response.data else None

    if not study:
        logger.error(f"Study with id {study_id} not found")
        return None, None, None, None

    # Use study's language as fallback if participant language is not set
    if not participant_language:
        participant_language = study.get('language', 'en')
        logger.info(f"Participant {participant_id} has no language set, using study language: {participant_language}")

    # Fetch study questions by study_id
    questions_response = supabase_client.table("studies_questions").select("*").eq("study_id", study_id).order("order", desc=False).execute()
    questions = questions_response.data if questions_response.data else []

    if not questions:
        logger.warning(f"No questions found for study_id {study_id}")
        
    agent_resp = supabase_client.table('studies_agents').select('*').eq('study_id', study_id).execute()
    if not agent_resp.data:
        logger.error(f"No agent configuration found for study_id {study_id}")
        return None, None, None, None
    agent = agent_resp.data[0]

    return study, questions, agent, participant_language
