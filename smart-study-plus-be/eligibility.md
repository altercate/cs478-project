# Adaptive Test Generation Rules

## Eligibility Rules

### Book-Based Study Guides
A user is eligible to generate an adaptive test for a chapter when:

1. The user has completed **ALL** practice tests for **EVERY section** within that chapter.
2. This is tracked through the `topic_mastery_data` collection, which stores submission records for each section.
3. The system checks if each required section in the chapter has at least one submission from the user.
4. If any section is missing a submission, the user is **not** eligible for the adaptive test.
5. This ensures **comprehensive coverage** of the chapter material before adaptive testing.

### Slides-Based Study Guides
A user is eligible to generate an adaptive test when:

1. The user has completed **ALL** available practice tests for the entire slides guide.
2. The system queries the `test_submissions` collection to check:
   - All practice tests with `guide_type: "slides"` and matching `study_guide_id`
   - Whether the user has submitted at least one response for each test.
3. Since slides guides have a **flatter structure** (without chapters/sections), eligibility is based solely on test completion.
4. This approach ensures **all topics** in the slides guide have been covered before generating an adaptive test.

## Adaptive Test Generation Strategy
Once eligible, the **adaptive test** will be generated using the **priority scoring system** to focus on areas where the user needs the most improvement.

## Question Selection Logic

The system identifies three categories of questions:

### Incorrect Questions with High Confidence (Priority Score: 2.0)
- These represent **misconceptions** where the user was confident but wrong.
- **Definition:** `is_correct == False` and `confidence_level >= 0.8`
- **Priority:** Highest, as they indicate fundamental misunderstandings.

### Incorrect Questions with Normal/Low Confidence (Priority Score: 1.0)
- These are questions the user got wrong but wasn't highly confident about.
- **Definition:** `is_correct == False` and `confidence_level < 0.8`
- **Priority:** Medium, as they highlight knowledge gaps.

### Correct Questions with Low Confidence (Priority Score: 0.5)
- These represent areas where the user got the right answer but was unsure.
- **Definition:** `is_correct == True` and `confidence_level <= 0.4`
- **Priority:** Lowest, but still included to strengthen areas of uncertainty.

## Confidence Thresholds

```python
LOW_CONFIDENCE_THRESHOLD = 0.4  # Questions with confidence <= 0.4 are considered low confidence
HIGH_CONFIDENCE_THRESHOLD = 0.8  # Questions with confidence >= 0.8 are considered high confidence
```

## Visualization of Processes

### Eligibility Checking Process

```plantuml
@startuml Eligibility Check Process
skinparam backgroundColor white
skinparam ArrowColor #666666
skinparam ActivityBorderColor #999999
skinparam ActivityBackgroundColor #f5f5f5
skinparam shadowing false

start
:Check study guide type;
if (Is slides-based guide?) then (yes)
  :Get all practice tests for the guide;
  :Get user's test submissions;
  if (User completed all practice tests?) then (yes)
    :User is eligible;
  else (no)
    :User is not eligible;
  endif
else (no)
  :Get all sections for the target chapter;
  :Get user's mastery submissions;
  if (User completed all chapter sections?) then (yes)
    :User is eligible;
  else (no)
    :User is not eligible;
  endif
endif
stop
@enduml
```

### Question Priority Assignment

```plantuml
@startuml Question Priority Assignment
skinparam backgroundColor white
skinparam ArrowColor #666666
skinparam ActivityBorderColor #999999
skinparam ActivityBackgroundColor #f5f5f5
skinparam NoteBorderColor #999999
skinparam NoteBackgroundColor #f0f0f0
skinparam shadowing false

start
:Process user's question response;

if (Is answer correct?) then (yes)
  if (Confidence level <= 0.4?) then (yes)
    :Assign Priority 0.5;
    note right: Correct but low confidence\nUncertainty area
  else (no)
    :No priority - exclude from adaptive test;
    note right: Correct with good confidence\nAlready mastered
  endif
else (no)
  if (Confidence level >= 0.8?) then (yes)
    :Assign Priority 2.0;
    note right: Incorrect with high confidence\nMisconception
  else (no)
    :Assign Priority 1.0;
    note right: Incorrect with normal/low confidence\nKnowledge gap
  endif
endif

:Add to candidate pool if has priority;
stop
@enduml
```

### Adaptive Test Generation Process

```plantuml
@startuml Adaptive Test Generation Process
skinparam backgroundColor white
skinparam ArrowColor #666666
skinparam ActivityBorderColor #999999
skinparam ActivityBackgroundColor #f5f5f5
skinparam PartitionBorderColor #999999
skinparam PartitionBackgroundColor #ffffff
skinparam shadowing false

|Eligibility Check|
start
:Check if user is eligible;
if (Is eligible?) then (yes)
  |Question Pooling|
  :Get latest user submissions;
  :Extract questions with priority scores;
  :Sort by priority (highest first);
  
  |Original Question Retrieval|
  :Fetch original questions from study guide;
  :Create maps indexed by question text;
  
  |Question Selection|
  :Initialize selected_questions_texts set;
  :Initialize adaptive_questions_mc and adaptive_questions_sa;
  
  while (More candidate questions?) is (yes)
    :Get next highest priority question;
    if (Already in selected_questions_texts?) then (yes)
      :Skip (duplicate);
    else (no)
      if (Text matches original question?) then (yes)
        :Add to appropriate question pool;
        :Add to selected_questions_texts;
      else (no)
        :Log and skip (no match);
      endif
    endif
  endwhile (no)
  
  |Test Creation|
  if (Any questions selected?) then (yes)
    :Create adaptive test document;
    :Save to database;
    :Return test to user;
  else (no)
    :Return "no questions" message;
  endif
else (no)
  :Return "not eligible" message;
endif
stop
@enduml
```

### Question Matching Algorithm

```plantuml
@startuml Question Matching Algorithm
skinparam backgroundColor white
skinparam ArrowColor #666666
skinparam SequenceLifeLineBorderColor #999999
skinparam SequenceBoxBorderColor #999999
skinparam ParticipantBorderColor #999999
skinparam ParticipantBackgroundColor #f5f5f5
skinparam NoteBackgroundColor #f0f0f0
skinparam NoteBorderColor #999999
skinparam shadowing false

participant "Candidate\nQuestion Pool" as CandidatePool
participant "Matching\nAlgorithm" as Matcher
participant "Original MC\nQuestions Map" as MCMap
participant "Original SA\nQuestions Map" as SAMap
participant "Selected\nQuestions Set" as Selected
participant "Adaptive\nTest" as Test

note over CandidatePool: Questions sorted by priority

loop for each candidate question
    CandidatePool -> Matcher: Get next question (highest priority first)
    Matcher -> Matcher: Extract question text and type
    
    alt question already selected
        Matcher -> Selected: Check if text in set
        Selected --> Matcher: Text already exists
        Matcher -> Matcher: Skip (duplicate)
    else question not yet selected
        Matcher -> Selected: Check if text in set
        Selected --> Matcher: Text not found
        
        alt question type is "multiple_choice"
            Matcher -> MCMap: Find by question text
            
            alt match found
                MCMap --> Matcher: Return original question
                Matcher -> Test: Add to adaptive_questions_mc
                Matcher -> Selected: Add text to selected set
            else no match
                MCMap --> Matcher: No match found
                Matcher -> Matcher: Log and skip
            end
            
        else question type is "short_answer"
            Matcher -> SAMap: Find by question text
            
            alt match found
                SAMap --> Matcher: Return original question
                Matcher -> Test: Add to adaptive_questions_sa
                Matcher -> Selected: Add text to selected set
            else no match
                SAMap --> Matcher: No match found
                Matcher -> Matcher: Log and skip
            end
        end
    end
end

@enduml
```

## Question Matching Process

The process of matching weak questions with original questions involves several steps:

1. **Candidate Pool Creation**
   - Questions from the user's latest submissions are evaluated based on correctness and confidence
   - Each question is assigned a priority score (2.0, 1.0, or 0.5) based on the criteria above
   - Questions are sorted by priority score (highest to lowest)

2. **Original Question Retrieval**
   - The system fetches original questions from the relevant study guide
   - For standard guides: questions are pulled from the specific chapter
   - For slides guides: questions are pulled from all topics

3. **Text-Based Matching**
   - Each weak question is matched to an original question based on question text
   - The system creates maps of original questions indexed by their text:
     ```python
     original_mc_map_by_text = {q.get("question"): q for q in original_mc_pool if q.get("question")}
     original_sa_map_by_text = {q.get("question"): q for q in original_sa_pool if q.get("question")}
     ```
   - This enables exact text matching regardless of question structure differences

4. **Duplicate Prevention**
   - The system tracks already-selected questions in a set:
     ```python
     selected_question_texts = set()
     ```
   - Each question is checked against this set to prevent duplicates
   - This ensures each unique question appears only once in the adaptive test

5. **Question Selection**
   - Questions are selected based on their priority score and question type (MC or SA)
   - The original question formats are used to ensure consistency
   - If a match cannot be found for a weak question, it is logged and skipped

This matching approach ensures that:
- Questions retain all their original properties (choices, correct answers, etc.)
- The adaptive test presents questions in their intended format
- Higher-priority questions (misconceptions) are included first
- Each unique question appears only once in the test

