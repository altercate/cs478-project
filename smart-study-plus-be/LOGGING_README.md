# Logging and Analytics System

This document outlines the logging and analytics system that has been added to the FRM application. The system allows for log aggregation, exporting, and analytics without changing the existing database structure.

## Features

### 1. Log Aggregation

The system aggregates user activity data from multiple collections:
- Hints - User hint requests
- Question Chat Histories - User chat interactions
- Test Submissions - User test activity and performance

All activity is standardized with common fields:
- `activity_id` - Unique identifier for the activity
- `activity_type` - Categorized activity type
- `user_id` - The user who performed the activity
- `timestamp` - Standardized ISO-8601 timestamp
- Additional context-specific fields

### 2. Log Exporting

Data can be exported in multiple formats:
- JSON format for programmatic use
- CSV format for spreadsheet analysis

### 3. Analytics with MongoDB Aggregation Pipeline

The system uses MongoDB aggregation pipelines for:
- User activity summaries
- Daily activity tracking
- Study guide performance metrics
- Question difficulty analysis

## API Endpoints

### User Activity Logs

```
GET /api/logs/user/{user_id}/activity
```

**Query Parameters:**
- `start_date` (optional) - ISO format start date (YYYY-MM-DD)
- `end_date` (optional) - ISO format end date (YYYY-MM-DD)
- `activity_type` (optional) - Filter by activity type

**Example:**
```
GET /api/logs/user/user123/activity?start_date=2023-01-01&end_date=2023-12-31&activity_type=Hint%20Request
```

### Study Guide Activity Logs

```
GET /api/logs/study-guides/activity
```

**Query Parameters:**
- `guide_ids` - List of study guide IDs to query
- `start_date` (optional) - ISO format start date
- `end_date` (optional) - ISO format end date

**Example:**
```
GET /api/logs/study-guides/activity?guide_ids=guide1&guide_ids=guide2&start_date=2023-01-01
```

### Export User Logs (CSV)

```
GET /api/logs/user/{user_id}/export/csv
```

**Query Parameters:** Same as activity logs endpoint

### Export User Logs (JSON)

```
GET /api/logs/user/{user_id}/export/json
```

**Query Parameters:**
- Same as activity logs endpoint
- `download` (boolean) - Whether to download as a file or return in response

### User Activity Summary

```
GET /api/logs/analytics/user/{user_id}/summary
```

**Query Parameters:**
- `days` - Number of days to look back (default: 30)

### User Daily Activity

```
GET /api/logs/analytics/user/{user_id}/daily-activity
```

**Query Parameters:**
- `days` - Number of days to look back (default: 30)

### Study Guide Performance Metrics

```
GET /api/logs/analytics/study-guide/{study_guide_id}/performance
```

### Question Difficulty Analysis

```
GET /api/logs/analytics/study-guide/{study_guide_id}/question-difficulty
```

### Export Study Guide Data

```
POST /api/logs/study-guides/export/{format}
```

**Path Parameters:**
- `format` - "csv" or "json"

**Request Body:**
```json
{
  "guide_ids": ["guide1", "guide2"],
  "start_date": "2023-01-01", 
  "end_date": "2023-12-31"
}
```

### Analytics Dashboard

```
GET /api/logs/analytics/dashboard/{user_id}
```

**Query Parameters:**
- `days` - Number of days for activity data (default: 30)

### User Profile API

#### Centralized User Profile

Retrieve a comprehensive user profile that consolidates data from multiple collections.

**Endpoint:** `GET /api/logs/user/{user_id}/profile`

This endpoint provides a complete view of a user's activity across the platform, including:
- User information (email)
- Test submissions with detailed question-level data
- Analytics metrics (test averages, confidence scores)
- Adaptive test submissions
- Total study time calculation

**Request:**
```
GET /api/logs/user/{user_id}/profile
```

**Response:**
```json
{
  "user_id": "user123",
  "email": "user@example.com",
  "test_submissions": [
    {
      "_id": "67e9fb22d64c32b08c57e26e",
      "user_id": "user123",
      "test_id": "test456",
      "study_guide_id": "guide789",
      "study_guide_title": "MongoDB Atlas",
      "questions": [
        {
          "question_id": "0",
          "question": "What cloud platforms does MongoDB Atlas run on?",
          "user_answer": "C",
          "correct_answer": "A",
          "is_correct": false,
          "explanation": "MongoDB Atlas is a cloud database that runs on AWS, Azure, and Google Cloud infrastructure.",
          "choices": {
            "A": "AWS, Azure and Google Cloud",
            "B": "AWS, IBM Cloud and Google Cloud",
            "C": "Azure, IBM Cloud and Oracle Cloud",
            "D": "Google Cloud, Oracle Cloud and AWS"
          },
          "question_type": "multiple_choice",
          "topic_id": "intro_mongodb_atlas",
          "topic_name": "Introduction to MongoDB Atlas",
          "confidence_level": 0.4
        },
        {
          "question_id": "sa_0",
          "question": "Explain the purpose of MongoDB Atlas.",
          "user_answer_text": "MongoDB Atlas is a cloud database service that allows for easy deployment and management of MongoDB databases.",
          "ideal_answer": "MongoDB Atlas is a fully managed cloud database service that provides automated deployment, scaling, and operations of MongoDB across AWS, Google Cloud, and Azure.",
          "is_correct": true,
          "feedback": "Good answer!",
          "question_type": "short_answer",
          "topic_id": "intro_mongodb_atlas",
          "topic_name": "Introduction to MongoDB Atlas",
          "confidence_level": 0.8
        }
      ],
      "score": 50.0,
      "accuracy": 50.0,
      "total_questions": 2,
      "multiple_choice_count": 1,
      "short_answer_count": 1,
      "short_answer_correct": 1,
      "time_taken": 125.5,
      "submitted_at": "2025-03-31T02:17:06.559Z",
      "status": "completed",
      "wrong_questions": [
        {
          "question_id": "0",
          "question": "What cloud platforms does MongoDB Atlas run on?",
          "user_choice": "C",
          "correct_answer": "A",
          "wrong_count": 1
        }
      ],
      "section_title": "Introduction",
      "chapter_title": "MongoDB Basics"
    }
  ],
  "test_analytics": {
    "total_submissions": 10,
    "average_accuracy": 78.5,
    "average_confidence": 68.2
  },
  "adaptive_tests_submission": [
    {
      "_id": "67ea00a2ad7f796e3e8b16c1",
      "user_id": "user123",
      "practice_test_id": "practice456",
      "study_guide_id": "guide789",
      "chapter_title": "Chapter 20",
      "score": 40,
      "accuracy": 40,
      "total_questions": 5,
      "time_taken": 68,
      "questions": [
        {
          "question_id": "0",
          "question": "Which of the following best describes the purpose of clustering in data analysis?",
          "question_type": "multiple_choice",
          "user_answer": "A",
          "correct_answer": "B",
          "is_correct": false,
          "choices": {
            "A": "To predict future data points accurately",
            "B": "To group similar objects into categories",
            "C": "To increase the dimensionality of data",
            "D": "To eliminate noise from datasets"
          }
        }
      ],
      "submission_id": "67ea00a2ad7f796e3e8b16c0",
      "submitted_at": "2025-03-31T02:40:34.935171+00:00"
    }
  ],
  "study_hours": 5.43
}
```

#### Question Type Handling

The user profile endpoint supports two primary question types:

1. **Multiple Choice Questions**
   - Contains `user_answer`, `correct_answer`, and `choices` fields
   - Requires explanation for incorrect answers
   - May contain confidence levels to track user certainty

2. **Short Answer Questions**
   - Contains `user_answer_text` and `ideal_answer` fields instead of multiple choice options
   - Includes `feedback` field with instructor comments
   - May contain `reference_part` and `student_part` for detailed feedback
   - May have `judgment` score for partial credit evaluation

#### Wrong Questions Analysis

The `wrong_questions` array provides a simplified view of questions that were answered incorrectly, making it easier to identify areas where users are struggling. For each wrong question, the system records:

- Question ID and text
- User's incorrect choice
- The correct answer
- A count of how many times this question has been answered incorrectly by the user

#### Study Hours Calculation

The `study_hours` metric is calculated by summing the time spent on all test submissions and converting from seconds to hours. This provides a comprehensive view of total engagement time.

**Use Cases:**
- Retrieve a comprehensive user profile for dashboards
- Generate detailed user reports
- Track overall performance across different test types
- Compare performance on multiple choice vs. short answer questions
- Provide personalized learning recommendations based on wrong answers
- Measure user engagement through study hours

## Usage Examples

### Retrieving User Activity

```