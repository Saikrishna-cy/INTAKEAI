-- Fix: Analysis_questions.Participant_id FK pointed to studies_questions (wrong).
-- It must reference studies_participant_responses because Participant_id holds
-- the participant response UUID, not a question UUID.
--
-- Run this migration once in the Supabase SQL editor.

ALTER TABLE "public"."Analysis_questions"
  DROP CONSTRAINT IF EXISTS "Analysis_questions_Participant_id_fkey";

ALTER TABLE "public"."Analysis_questions"
  ADD CONSTRAINT "Analysis_questions_Participant_id_fkey"
  FOREIGN KEY ("Participant_id")
  REFERENCES "public"."studies_participant_responses"("id")
  ON DELETE CASCADE;
