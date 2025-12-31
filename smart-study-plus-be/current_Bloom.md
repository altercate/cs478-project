# Bloom's Mastery Learning Flow Documentation

This document outlines the implemented logic for student progression, mastery tracking, remediation, and test retries, inspired by Bloom's Mastery Learning theory but with specific adaptations.

## Core Principles

1.  **Mastery Definition:** A topic or section is considered **mastered** when a student achieves a certain accuracy threshold on the associated practice test. This threshold is defined in `bloom_mastery_service.py` and `mastery_service.py` via `MASTERY_THRESHOLD.accuracy_threshold` (typically 80%).
2.  **Attempt Limit:** Students generally have a maximum number of attempts before specific interventions occur. This is defined by `MASTERY_THRESHOLD.max_attempts_before_remediation` (typically 3 attempts).
3.  **Prerequisites:** Topics/tests can have prerequisites. A user generally needs to **master** the prerequisite topics/tests to unlock the next item in the sequence.

## Progression Logic (Unlocking Subsequent Tests/Topics)

1.  **Initial State:** Users start with access to topics/tests that have no prerequisites.
2.  **Unlocking:** A topic/test is unlocked when its prerequisites are met.
    *   The functions `is_topic_unlocked` and `is_test_unlocked` in `bloom_mastery_service.py` determine this status.
    *   Typically, a prerequisite is met when the corresponding topic/test is marked as **mastered**.
3.  **Checking Status:**
    *   The frontend checks topic/test status using API endpoints like `/mastery/topic-status/...` and `/mastery/test-status/...` defined in `mastery_routes.py`.
    *   These routes call the underlying service functions (`is_topic_unlocked`, `is_test_unlocked`).
4.  **Deviation/Adaptation (Proceeding without Mastery):**
    *   A key adaptation exists: If a user fails to achieve mastery after the maximum allowed attempts (e.g., 3), the system *may* still allow progression.
    *   In `mastery_service.py`, the `process_test_attempt` function calls `update_prerequisites_status` when `attempt_number == MAX_ATTEMPTS` and `mastered` is `False`.
    *   The `update_prerequisites_status` function then *might* update the status of the prerequisite in the `topic_mastery_data` collection to allow dependent items to become unlocked, potentially setting a `prerequisite_status` like `"attempted_all_allowed"` and `can_proceed: True`.
    *   **Note:** This differs from a strict Bloom model where mastery is the *only* way to progress. This implementation seems to allow moving on after demonstrating sufficient effort (3 attempts) and potentially completing remediation/review, even without hitting the 80% threshold on that specific item. The actual unlock might still depend on how `is_topic_unlocked` interprets this status.

## Test Attempt Cycle (`process_test_attempt` in `mastery_service.py`)

This function handles the outcome of each test submission:

1.  **Submission Received:** Data includes user/test/guide IDs, questions, score, accuracy, time, retry status, etc.
2.  **Calculate Mastery:** `mastered` flag is set based on `accuracy >= MASTERY_THRESHOLD.accuracy_threshold`.
3.  **Store Attempt:** A new attempt object (with attempt number, score, accuracy, questions, mastered status, etc.) is created. This is added to the `attempts` array within the main `test_submissions` document for that user/test.
4.  **Update Submission Document:** The main `test_submissions` document is updated with the latest results (score, accuracy, overall `mastered` status, `attempt_number`, `total_attempts`).
5.  **Determine Next Steps:**
    *   **If Mastered (Any Attempt):**
        *   `mastered` = `True`
        *   `needs_remediation` = `False`
        *   `can_retry` = `True` (User can optionally retry even if mastered)
        *   `sync_mastery_status` is called to update the overall topic mastery data, which subsequently helps unlock dependent items.
    *   **If Not Mastered (Attempts 1 or 2):**
        *   `mastered` = `False`
        *   `needs_remediation` = `False`
        *   `can_retry` = `True`
        *   User can retry immediately.
    *   **If Not Mastered (Attempt 3 or Max Attempts):**
        *   `mastered` = `False`
        *   `needs_remediation` = `True` (Triggers remediation flow)
        *   `review_recommended` = `True`
        *   `can_retry` = `False` (Retry blocked *until* remediation/review is viewed)
        *   `can_proceed` = `False` (Progression blocked *until* remediation/review viewed AND mastery achieved on retry *or* the deviation logic kicks in)
        *   `update_prerequisites_status` is called (Potential override for unlocking next item, as described in Progression Logic).

## Remediation / Review Flow

1.  **Trigger:** Occurs when `needs_remediation: true` or `review_recommended: true` is set on the `test_submissions` document (usually after 3 failed attempts).
2.  **Frontend:** The results page (`results/page.tsx`) detects this status and shows a "View Remediation Material" or "Review Remediation Materials" button.
3.  **Backend Request:** Clicking the button navigates the user to the remediation page (`remediation/page.tsx` or `review/page.tsx`), which triggers a backend request to `/mastery/get-remediation` or `/mastery/review-materials` (`mastery_routes.py`).
4.  **Content Generation:**
    *   The backend route calls `get_knowledge_gaps` (`mastery_service.py`), which analyzes the incorrect questions from the *latest* attempt stored in the `test_submissions.attempts` array.
    *   It then calls `generate_remediation_content` (`mastery_service.py`), which uses the identified gaps and fetches relevant content (`key_concepts`, `source_texts`, etc.) from the original study guide document (`study_guides` or `study_guides_slides` collection).
    *   The generated `RemediationContent` object is created.
5.  **Storing Remediation:** The generated `RemediationContent` is pushed into the `remediation_content` array within the *same* `test_submissions` document. The submission is also updated with `remediation_provided: true`, `needs_remediation: true`, and `can_retry: false`.
6.  **Viewing Remediation:**
    *   The user reviews the content on the remediation/review page.
    *   The frontend automatically (or via user action) calls `/mastery/mark-remediation-viewed` or `/mastery/mark-review-viewed` (`mastery_routes.py`, using functions from `remediation.ts`).
7.  **Updating Status:** The backend route updates the `test_submissions` document:
    *   Sets `remediation_viewed: true` (or `review_viewed: true`).
    *   Crucially, sets `can_retry: true`.
    *   `can_proceed` remains `False` at this stage.

## Retry Logic (After Remediation/Review)

1.  **Eligibility:** The user is now eligible to retry because `can_retry: true` was set after viewing remediation/review.
2.  **Frontend Action:** The user clicks the "Retry Test" button on the results page.
3.  **Backend Request:** The frontend (`remediation.ts`) calls `/mastery/retry-test` (`mastery_routes.py`).
4.  **Backend Check:** The route confirms `can_retry` is true.
5.  **User Retakes Test:** The user is redirected to the quiz page to start a new attempt (e.g., attempt 4).
6.  **Submission Processing:** The new submission is processed by `process_test_attempt` again:
    *   If mastery is achieved (>= 80%): `mastered` becomes `True`. `sync_mastery_status` updates the overall topic status. The user can now proceed as the prerequisite is met.
    *   If mastery is *still* not achieved: `mastered` remains `False`. `can_retry` might become `True` again (if attempts < hard limit, though typically progression relies on the 3-attempt unlock deviation now). `can_proceed` likely remains `False` based on strict mastery check.

## Key Data Fields (`test_submissions` collection)

*   `user_id`, `test_id`, `study_guide_id`, `section_title`, `chapter_title`
*   `score`, `accuracy` (Latest attempt's values usually mirrored here)
*   `mastered`: (Boolean) Overall mastery status for this test based on the latest attempt.
*   `attempt_number`: The number of the latest attempt.
*   `total_attempts`: Total number of attempts made.
*   `attempts`: (Array) Stores details of each individual attempt (score, accuracy, questions, mastered status for *that* attempt, etc.).
*   `needs_remediation`: (Boolean) Flag indicating remediation is required (usually after 3 failed attempts).
*   `remediation_provided`: (Boolean) Flag indicating remediation content has been generated and stored.
*   `remediation_viewed`: (Boolean) Flag indicating the user has accessed the remediation content.
*   `remediation_content`: (Array) Stores the generated remediation objects.
*   `review_recommended`: (Boolean) Similar to `needs_remediation`, possibly for slightly different handling.
*   `review_viewed`: (Boolean) Similar to `remediation_viewed`.
*   `can_retry`: (Boolean) Indicates if the user is currently allowed to retry the test.
*   `can_proceed`: (Boolean) Flag potentially used to explicitly allow proceeding, often tied to the deviation logic.
*   `mastered_on_first_attempt`: (Boolean) Tracks if mastery was achieved in the very first attempt.
