# Smart Study+ Backend

## Overview

The Smart Study+ backend serves as the foundation for an advanced learning and assessment platform built with FastAPI and MongoDB. This system provides comprehensive APIs for managing user interactions, study materials, tests, and detailed analytics for educational content.

## Core Capabilities

### User Management

The platform maintains user profiles with academic progress tracking, study hours, and personalized settings. Authentication is managed through Supabase, with user identification handled client-side for a more secure, token-based approach

### Study Guide Management

The system provides a structured way to organize educational content:
- Hierarchical organization of study materials
- Topic-based categorization
- Comprehensive search capabilities
- Versioning and history tracking

### Testing and Assessment

The assessment system supports:
- Multiple choice questions
- Short answer questions with AI-assisted grading
- Practice tests with immediate feedback
- Timed assessments
- Performance analytics

### AI-Powered RAG Learning Assistant

The platform includes a Retrieval-Augmented Generation (RAG) system that:
- Provides contextual hints for challenging questions
- Offers intelligent chat support for questions
- Generates personalized explanations based on study materials
- Maintains conversation history for continuity

### Mastery Tracking System

The mastery system provides personalized learning through:
- Topic-specific mastery tracking with weighted scoring
- Separate handling for standard and slides-based study guides
- Adaptive test generation based on user performance data
- Detailed submission analysis for targeted improvement
- Chapter-based mastery progression

### Advanced Logging and Analytics

The newly implemented logging and analytics system offers:

- **Comprehensive Activity Tracking**: Unified view of user activities across the platform
- **User Performance Analytics**: Detailed metrics on user engagement and performance
- **Centralized User Profiles**: Consolidated data from multiple sources in a single endpoint
- **Multiple Question Type Support**: Handling both multiple-choice and short-answer questions
- **Export Capabilities**: Data can be exported in CSV or JSON formats
- **Study Guide Performance Metrics**: Analytics on the effectiveness of educational materials
- **Question Difficulty Analysis**: Identification of challenging questions for content improvement

## API Structure

The backend is organized into several key API domains:

- `/api/user/` - User profile and session management
- `/api/study-guide/` - Study material organization and access
- `/api/tests/` - Test creation, submission, and results
- `/api/rag/` - AI-assisted learning support
- `/api/logs/` - Comprehensive activity logging and analytics
- `/api/mastery/` - Topic mastery tracking and adaptive testing

## Logging and Analytics Features

The logging system provides the following endpoints:

- **Activity Types** - `GET /api/logs/activity-types`
  - Returns available activity categories for filtering logs

- **User Activity Logs** - `GET /api/logs/user/{user_id}/activity`
  - Retrieves detailed user activity with filtering by date ranges and activity types

- **Study Guide Activity** - `GET /api/logs/study-guides/activity`
  - Tracks performance for specific study materials across users

- **Log Export** - `GET /api/logs/user/{user_id}/export/csv` or `/export/json`
  - Enables data export in CSV or JSON formats for offline analysis

- **Analytics Dashboards** - Various endpoints under `/api/logs/analytics/`
  - Provides metrics on user engagement, activity summaries, and performance

- **User Profile** - `GET /api/logs/user/{user_id}/profile`
  - Returns a comprehensive view of user activity and performance
  - Includes test submissions, adaptive tests, and analytics in a single request

For detailed information about all available logging endpoints and response formats, please refer to the [Logging and Analytics Documentation](LOGGING_README.md).

## Mastery System Features

The mastery system provides the following endpoints:

- **Topic Mastery Data** - `GET /api/mastery/{user_id}`
  - Retrieves user-specific mastery data across all study guides
  - Optionally filters by study guide ID

- **Topic-Specific Mastery** - `GET /api/mastery/{user_id}/{study_guide_id}/{topic_id}`
  - Returns detailed mastery information for a specific topic

- **Update Mastery** - `POST /api/mastery/update`
  - Updates topic mastery data based on test submissions
  - Handles different guide types (standard or slides)

- **Generate Adaptive Test** - `POST /api/mastery/generate-adaptive-test`
  - Creates personalized tests focusing on weak areas
  - Requires completion of prerequisite standard tests

- **Adaptive Test Management** - Multiple endpoints under `/api/adaptive-tests/`
  - List, submit, and retrieve adaptive tests
  - Track performance on adaptive assessments

The mastery system intelligently calculates mastery scores using a weighted algorithm that considers:
- Accuracy (50% weight): Percentage of correct answers
- Recency (30% weight): How recently the user interacted with the content
- Confidence (20% weight): Self-reported confidence levels on answers

## Technologies

- **FastAPI**: High-performance Python web framework
- **MongoDB**: NoSQL database for flexible data storage
- **Pydantic**: Data validation and settings management
- **OpenAI**: Advanced language models for AI assistance
- **Docker**: Containerization for consistent deployments
- **Pandas**: Data manipulation for analytics and exports

## Architecture

The codebase follows a clean architecture pattern:
- **Routes**: API endpoint definitions and request handling
- **Services**: Core business logic and data processing
- **Schemas**: Data validation and response models
- **Database**: Connection and data access layer

This design ensures separation of concerns, maintainability, and scalability as the platform evolves.

## Documentation

API documentation is available at the `/docs` endpoint when running the service locally, providing interactive documentation for all available endpoints.

## Project Structure
```plaintext
├── Dockerfile
├── README.md
├── app
│   ├── database
│   │   ├── connection.py
│   │   └── init_db.py
│   ├── main.py
│   ├── middleware
│   │   └── auth_middleware.py
│   ├── models
│   │   ├── log_model.py
│   │   ├── question_model.py
│   │   ├── rag_model.py
│   │   ├── study_guide_model.py
│   │   ├── tests_model.py
│   │   ├── topic_model.py
│   │   └── user_model.py
│   ├── routes
│   │   ├── logging_routes.py
│   │   ├── mastery_routes.py
│   │   ├── question_routes.py
│   │   ├── rag_routes.py
│   │   ├── study_guide_routes.py
│   │   ├── tests_routes.py
│   │   └── user_routes.py
│   ├── schemas
│   │   ├── bkt_schema.py
│   │   ├── logging_schemas.py
│   │   ├── question_schema.py
│   │   ├── rag_schema.py
│   │   ├── study_guide_schemas.py
│   │   ├── tests_schema.py
│   │   ├── topic_mastery_schemas.py
│   │   └── user_schema.py
│   ├── services
│   │   ├── bkt_service.py
│   │   ├── logging_service.py
│   │   ├── mastery_service.py
│   │   ├── question_service.py
│   │   ├── rag_service.py
│   │   ├── study_guide_service.py
│   │   ├── tests_service.py
│   │   └── user_service.py
│   ├── study_guide_slides_fixed.py
│   └── utils
│       ├── analytics.ipynb
│       ├── autograding.py
│       └── messages.py
├── docker-compose.prod.yml
├── docker-compose.yml
├── main.py
├── requirements.txt
```

## API Endpoints

All API endpoints now expect the `user_id` to be provided by the client, either as a query parameter or in the request body.

### User Routes

- `POST /api/user/session/start` - Start a user session
- `POST /api/user/session/end` - End a user session
- `GET /api/user/study-hours/{user_id}` - Get study hours for a user
- `GET /api/user/test-analytics/{user_id}` - Get test analytics for a user
- `GET /api/user/test-analytics/{user_id}/{study_guide_id}` - Get study guide-specific analytics for a user
- `GET /api/user/{user_id}` - Get user information
- `PUT /api/user/{user_id}` - Update user information
- `POST /api/user/notes` - Save a user's note for a question

### Test Routes

- `GET /api/tests/progress` - Get user progress
- `GET /api/tests/results` - Get user test results
- `GET /api/tests` - Get all tests
- `GET /api/tests/practice-tests` - Get all practice tests
- `POST /api/tests/practice-tests/{test_id}/submit` - Submit practice test answers
- `GET /api/tests/practice-tests/{test_id}` - Get practice test details
- `GET /api/tests/practice-tests/module/{module_id}` - Get practice tests by module
- `GET /api/tests/{test_id}` - Get test details
- `POST /api/tests/{test_id}/submit` - Submit test answers

### Question Routes

- `GET /api/practice-questions` - Get all practice questions

### RAG Routes

- `POST /api/rag/fetch-hint` - Fetch a hint
- `POST /api/rag/generate-hint` - Generate a hint
- `POST /api/rag/answer-chat` - Chat with AI for answer support
- `POST /api/rag/chat-history` - Get chat history

### Logging Routes

- `GET /api/logs/activity-types` - Get available activity types for filtering
- `GET /api/logs/user/{user_id}/activity` - Get user activity logs with optional filters
- `GET /api/logs/study-guides/activity` - Get activity logs for specific study guides
- `GET /api/logs/user/{user_id}/export/csv` - Export user logs in CSV format
- `GET /api/logs/user/{user_id}/export/json` - Export user logs in JSON format
- `GET /api/logs/analytics/user/{user_id}/summary` - Get summary of user activity
- `GET /api/logs/analytics/user/{user_id}/daily-activity` - Get daily activity counts for a user
- `GET /api/logs/analytics/study-guide/{study_guide_id}/performance` - Get performance metrics for a study guide
- `GET /api/logs/analytics/study-guide/{study_guide_id}/question-difficulty` - Analyze question difficulty for a study guide
- `POST /api/logs/study-guides/export/{format}` - Export activity data for multiple study guides
- `GET /api/logs/analytics/dashboard/{user_id}` - Get comprehensive analytics dashboard data
- `GET /api/logs/user/{user_id}/profile` - Get a centralized user profile with consolidated data

### Mastery Routes

- `GET /api/mastery/{user_id}` - Get user topic mastery data, optionally filtered by study guide
- `GET /api/mastery/{user_id}/{study_guide_id}/{topic_id}` - Get topic-specific mastery data
- `POST /api/mastery/update` - Update topic mastery data based on test submissions
- `POST /api/mastery/generate-adaptive-test` - Generate an adaptive test focused on weak areas
- `GET /api/adaptive-tests/{user_id}` - List adaptive tests for a user
- `POST /api/adaptive-tests/submit` - Submit an adaptive test result
- `GET /api/adaptive-tests/submissions/{user_id}` - List adaptive test submissions for a user

