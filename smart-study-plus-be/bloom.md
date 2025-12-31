# Modified Bloom's Mastery Learning Implementation

## Theoretical Foundation

### Core Principles of Bloom's Mastery Theory
1. **Clear Learning Objectives**: Define specific, measurable criteria for "mastery"
2. **Formative Assessment**: Frequent testing to monitor progress
3. **Mastery-Based Progression**: Students must demonstrate mastery before advancing
4. **Corrective Feedback**: Guidance to help students understand and correct errors
5. **Additional Time & Resources**: Support for students who don't initially achieve mastery

### Modified Approach for Low-Question Tests
Our modified approach preserves the core principles while adapting to a system with few questions per test (2-5):

| Bloom's Principle | Standard Implementation | Our Modified Implementation |
|-------------------|-------------------------|----------------------------|
| Clear Learning Objectives | Define mastery thresholds | 80% accuracy threshold for mastery |
| Formative Assessment | Regular testing | Practice tests with immediate feedback |
| Mastery-Based Progression | Block progression until mastery | Require mastery before progression. After 3 failed attempts, must view remediation and then achieve mastery |
| Corrective Feedback | Detailed remediation | Mandatory remediation after 3 failed attempts |
| Additional Time & Resources | Remedial instruction | Multiple attempts + Remediation + Adaptive testing |

## Implementation Framework

### Learning Flow
```
Student attempts practice test
       ↓
Achieve 80% accuracy?
   ↓       ↓
  Yes     No 
   ↓       ↓
Mastered  Attempt again (up to 3 times)
   ↓       ↓
Unlock    Still not mastered after 3 attempts?
next test     ↓
          Must view remediation content
          ↓
          Retry test after viewing remediation
          ↓
          Achieve 80% accuracy?
          ↓       ↓
         Yes     No
          ↓       ↓
        Unlock   Cannot progress
       next test  (must achieve mastery)
          ↓
When chapter is 100% completed → Generate Adaptive Test
```

### Key Components

#### 1. Test Progression Rules
- Students need 80% accuracy to "master" a topic
- Limited to 3 attempts per test before remediation is required
- Prerequisites must be:
  - Mastered (80% accuracy achieved)
  - If 3 attempts made without mastery, then remediation must be viewed AND mastery must be achieved on subsequent attempts

#### 2. Adaptive Test Eligibility
- Generate adaptive tests when a student has **mastered** 60% of topics in a chapter
- All prerequisite topics must be mastered (80% accuracy) to access subsequent topics
- This ensures students have achieved sufficient mastery before advancing

#### 3. Question Selection Algorithm
- Focus adaptive tests on the student's weakest areas
- Prioritization scheme:
  - Highest priority: Questions from topics mastered after remediation
  - High priority: Questions from any non-mastered topics
  - Medium priority: Questions from mastered topics where mastery required multiple attempts
  - Low priority: Questions from easily mastered topics (achieved on first attempt)

#### 4. Dual-Purpose Adaptive Tests
- **Remediation Function**: Help students master difficult topics through targeted practice
- **Assessment Function**: Provide chapter-wide evaluation of student knowledge

## Technical Implementation

### 1. Remediation Requirement System

When a student fails to achieve mastery after 3 attempts:

```python
def process_test_attempt(user_id, test_id, ...):
    # ... existing code ...
    
    # Check if this is the 3rd attempt and still not mastered
    if attempt_number >= 3 and accuracy < MASTERY_THRESHOLD.accuracy_threshold:
        # Mark as requiring remediation and prevent progression
        db.test_submissions.update_one(
            {"_id": ObjectId(submission_id)},
            {"$set": {
                "needs_remediation": True,
                "can_proceed": False  # Block progression until remediation is viewed and mastery achieved
            }}
        )
        
        # Update the prerequisite system to enforce remediation and mastery
        update_prerequisites_status(user_id, study_guide_id, topic_id, 
                                   status="requires_remediation")
```

### 2. Modified Prerequisite Logic

```python
def is_test_unlocked(user_id, study_guide_id, topic_id, test_id):
    # ... existing code ...
    
    # Check prerequisites
    for prereq in prerequisites:
        # Only mastery counts as meeting requirements
        if not is_topic_mastered(user_id, study_guide_id, prereq.id):
            # Check if remediation was viewed and mastery achieved after that
            if has_viewed_remediation(user_id, study_guide_id, prereq.id) and 
               has_achieved_mastery_after_remediation(user_id, study_guide_id, prereq.id):
                continue
            return {"unlocked": False, "prerequisites": prerequisites, 
                    "all_prerequisites_met": False}
```

### 3. Enhanced Adaptive Test Generation

```python
def generate_adaptive_test(user_id, study_guide_id, chapter_title):
    # ... existing code ...
    
    # Find topics with different mastery statuses
    remediated_mastered_topics = get_remediated_mastered_topics(user_id, study_guide_id, chapter_title)
    non_mastered_topics = get_non_mastered_topics(user_id, study_guide_id, chapter_title)
    multi_attempt_topics = get_multi_attempt_mastered_topics(user_id, study_guide_id, chapter_title)
    
    # Apply priority multipliers to questions based on topic status
    for question in candidate_questions:
        # Base priority is set by correctness and confidence as before
        if question["topic_id"] in remediated_mastered_topics:
            question["priority_score"] *= 2.0  # Highest priority
        elif question["topic_id"] in non_mastered_topics:
            question["priority_score"] *= 1.5  # High priority
        elif question["topic_id"] in multi_attempt_topics:
            question["priority_score"] *= 1.2  # Medium priority
        # Questions from easily-mastered topics keep their original priority
```

## User Interface Implementation

### 1. Test Results Display

For students who haven't achieved mastery after 3 attempts:
```
📊 Test Results
Score: 60% (Mastery requires 80%)
Status: Attempted (3/3 attempts)

⚠️ Remediation Required
You must review the remediation materials before you can proceed.
Once you've completed the remediation, you must retry this test and achieve mastery.

[View Remediation Materials]
```

After viewing remediation but still not achieving mastery:
```
📊 Test Results
Score: 70% (Mastery requires 80%)
Status: Remediation Viewed, Still Needs Mastery

⚠️ Mastery Required
You've viewed the remediation materials, but you still need to achieve mastery on this test.

[Retry Test]
```

### 2. Learning Path Visualization

In the study guide overview or learning path:
- Topics with full mastery: ✅ Green checkmark
- Topics requiring remediation: 🔄 Yellow refresh icon
- Topics not attempted: ⭘ Gray circle
- Locked topics: 🔒 Lock icon

### 3. Remediation Materials Page

When a student clicks "View Remediation Materials":
- Show targeted content addressing specific knowledge gaps
- Highlight key concepts based on missed questions
- Include practice questions (non-graded) related to the concepts
- Prominent button to mark remediation as complete and return to the test

## Theoretical Justification

This stricter approach aligns with educational research showing:

1. **Mastery Requirements**: Setting firm mastery thresholds leads to better long-term retention (Kulik, Kulik, & Bangert-Drowns, 1990)

2. **Required Remediation**: Mandatory engagement with remedial content before retesting shows improved outcomes compared to optional remediation (Bloom, 1984)

3. **Deliberate Practice**: Requiring students to achieve mastery after remediation ensures deliberate practice, which is essential for skill development (Ericsson & Pool, 2016)

4. **Spaced Retrieval**: The remediation-retry cycle implements spaced retrieval practice, shown to be highly effective for long-term retention (Karpicke & Roediger, 2007)

## Current Implementation Status

We have successfully implemented:

1. ✅ **Remediation Requirement System**:
   - Modified `process_test_attempt()` to mark tests as requiring remediation after 3 failed attempts
   - Added fields to `TopicSubmission` to track remediation viewed status
   - Added logic to update prerequisite status to enforce remediation

2. ✅ **Modified Prerequisite System**:
   - Updated `is_test_unlocked()` to only allow progression after mastery is achieved
   - Implemented helper functions to check remediation viewing and post-remediation mastery status
   - Added `update_prerequisites_status()` function to update mastery data

3. ✅ **Enhanced Adaptive Test Generation**:
   - Modified `check_topic_eligibility()` to require 60% mastery of topics
   - Implemented helper functions to identify different topic statuses:
     - `get_remediated_mastered_topics()`
     - `get_non_mastered_topics()`
     - `get_multi_attempt_mastered_topics()`
   - Enhanced question prioritization in `generate_adaptive_test()` to apply different multipliers based on topic status

4. ⚠️ **Frontend Implementation**:
   - The UI changes outlined in this document need to be implemented separately

## Conclusion

This approach:
1. Enforces the mastery requirements of Bloom's Mastery Theory
2. Adapts effectively to a system with few questions per test
3. Ensures students achieve mastery of prerequisites before progression
4. Uses adaptive testing as a supplementary remediation mechanism
5. Maintains high standards while providing necessary support for achieving mastery
6. Takes advantage of existing system strengths

The implementation ensures that students demonstrate mastery of each topic, while providing the necessary support through remediation to help them achieve that mastery.

