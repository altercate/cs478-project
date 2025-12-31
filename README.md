# Smart Study+ 📚

An AI-powered study assistant that transforms learning materials into interactive study guides with practice tests, AI-generated hints, and comprehensive analytics.

## Project Structure

```
cs478-project/
├── smart-study-plus/        # Frontend (Next.js)
└── smart-study-plus-be/     # Backend (FastAPI)
```

---

## 🎨 Frontend (`smart-study-plus`)

A modern, responsive web application built with Next.js 15 and React 19.

### Tech Stack

| Technology | Purpose |
|------------|---------|
| **Next.js 15** | React framework with App Router |
| **React 19** | UI library |
| **TypeScript** | Type-safe development |
| **Tailwind CSS** | Utility-first styling |
| **Supabase** | Authentication & user management |
| **Jotai** | State management |
| **Framer Motion** | Animations |
| **Recharts** | Data visualization |
| **KaTeX / MathJax** | Math equation rendering |
| **SWR** | Data fetching & caching |

### Project Structure

```
src/
├── app/                  # Next.js App Router pages
│   ├── auth/             # Authentication pages (login, signup)
│   ├── dashboard/        # Main dashboard
│   ├── practice/         # Practice test interface
│   ├── leaderboard/      # User rankings
│   ├── settings/         # User preferences
│   └── help/             # Help & documentation
├── components/
│   ├── auth/             # Authentication components
│   ├── core/             # Core UI components
│   ├── dashboard/        # Dashboard widgets
│   ├── layout/           # Layout components
│   ├── practice/         # Practice test components
│   └── ui/               # Reusable UI primitives
├── config/               # Configuration files
├── interfaces/           # TypeScript interfaces
├── lib/                  # Utility libraries
├── stores/               # Jotai state stores
├── styles/               # Global styles
└── utils/                # Helper functions
```

### Key Features

- **📊 Dashboard**: Overview of study progress, analytics, and recent activity
- **📝 Practice Tests**: Multiple choice and short answer questions with instant feedback
- **🤖 AI Assistance**: Hints and explanations powered by RAG (Retrieval Augmented Generation)
- **📈 Analytics**: Track performance across topics with visual charts
- **🏆 Leaderboard**: Compare progress with other users
- **🌙 Theme Support**: Light/dark mode preferences

### Getting Started

```bash
cd smart-study-plus
yarn install
yarn dev
```

The app will be available at `http://localhost:3000`

### Environment Variables

Create a `.env.local` file:

```env
NEXT_PUBLIC_SUPABASE_URL=your_supabase_url
NEXT_PUBLIC_SUPABASE_ANON_KEY=your_supabase_anon_key
NEXT_PUBLIC_API_URL=http://localhost:8000
```

---

## ⚙️ Backend (`smart-study-plus-be`)

A RESTful API built with FastAPI, featuring AI-powered study guide generation and intelligent tutoring capabilities.

### Tech Stack

| Technology | Purpose |
|------------|---------|
| **FastAPI** | High-performance Python web framework |
| **MongoDB** | NoSQL database for flexible data storage |
| **OpenAI API** | GPT-powered hint generation & grading |
| **Colivara** | Document processing & RAG |
| **PyJWT** | JSON Web Token authentication |
| **Pandas** | Data analysis & processing |

### Project Structure

```
app/
├── database/             # MongoDB connection & config
├── middleware/           # Request middleware
├── models/               # Pydantic data models
├── routes/               # API route handlers
│   ├── user_routes.py    # User management endpoints
│   ├── study_guide_routes.py  # Study guide CRUD
│   ├── rag_routes.py     # AI hint & chat endpoints
│   ├── mastery_routes.py # Topic mastery tracking
│   └── ...
├── schemas/              # Request/response schemas
├── services/             # Business logic layer
│   ├── user_service.py
│   ├── study_guide_service.py
│   ├── rag_service.py    # RAG-based AI features
│   ├── mastery_service.py
│   └── ...
└── utils/                # Helper utilities
```

### API Endpoints

#### User Management
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/user/create` | Create new user |
| GET | `/api/user/{user_id}` | Get user details |
| PUT | `/api/user/{user_id}` | Update user info |
| POST | `/api/user/session/start` | Start study session |
| POST | `/api/user/session/end` | End study session |
| GET | `/api/user/study-hours/{user_id}` | Get study analytics |

#### Study Guides
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/study-guide/generate` | Generate from source file |
| GET | `/api/study-guide/all` | List all study guides |
| GET | `/api/study-guide/{title}` | Get by title |
| GET | `/api/study-guide/slides` | List slide-based guides |
| POST | `/api/study-guide/generate-practices` | Generate practice tests |

#### Practice Tests
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/study-guide/practice/{id}` | Get practice test |
| POST | `/api/study-guide/practice/submit` | Submit answers |
| GET | `/api/study-guide/practice/results/{user_id}` | Get user results |

#### AI Features (RAG)
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/rag/generate-hint` | Generate AI hint for question |
| POST | `/api/rag/fetch-hint` | Retrieve cached hint |
| POST | `/api/rag/answer-chat` | AI chat for study support |
| POST | `/api/rag/chat-history` | Get chat history |

#### Analytics
| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/user/test-analytics/{user_id}` | User test performance |
| GET | `/api/user/test-analytics/all/{user_id}` | All study guide analytics |

### Database Collections

| Collection | Description |
|------------|-------------|
| `users` | User profiles and preferences |
| `study_guides` | Text-based study guides with chapters |
| `study_guides_slides` | Slide-based study guides with topics |
| `practice_test` | Generated practice tests |
| `test_submissions` | User test submissions and answers |
| `test_analytics` | Aggregated test performance data |
| `study_guides_analytics` | Per-guide performance tracking |
| `topic_mastery` | Topic-level mastery scores |
| `user_sessions` | Study session tracking |
| `hints` | Cached AI-generated hints |
| `question_chat_histories` | AI chat conversation logs |

### Getting Started

```bash
cd smart-study-plus-be

# Create virtual environment
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows

# Install dependencies
pip install -r requirements.txt

# Run the server
uvicorn main:app --reload
```

The API will be available at `http://localhost:8000`

API documentation: `http://localhost:8000/docs`

### Environment Variables

Create a `.env` file:

```env
MONGODB_URI=mongodb://localhost:27017
DATABASE_NAME=smart_study_plus
OPENAI_API_KEY=your_openai_api_key
COLIVARA_API_KEY=your_colivara_api_key
JWT_SECRET=your_jwt_secret
```

### Docker Deployment

```bash
# Development
docker-compose up

# Production
docker-compose -f docker-compose.prod.yml up
```

---

## 🎯 Core Features

### 1. Study Guide Generation
Upload PDFs or slides and the system automatically generates:
- Structured chapters and sections
- Key concepts and explanations
- Multiple choice questions
- Short answer questions with ideal answers

### 2. Intelligent Practice Tests
- Adaptive question selection based on mastery level
- Real-time feedback on answers
- AI-powered short answer grading with detailed feedback
- Source page citations for each question

### 3. AI Tutoring (RAG)
- Context-aware hints based on source material
- Interactive chat for deeper understanding
- Maintains conversation history per question
- References specific pages from study materials

### 4. Mastery Tracking
- Topic-level confidence scoring
- Accuracy rate tracking
- Recency-weighted mastery calculations
- Weekly progress visualization

### 5. Analytics Dashboard
- Total study hours tracking
- Test performance trends
- Topic-by-topic breakdown
- Wrong question review

---

## 🛠️ Development

### Prerequisites
- Node.js 18+
- Python 3.10+
- MongoDB
- OpenAI API key

### Running Both Services

```bash
# Terminal 1: Backend
cd smart-study-plus-be
uvicorn main:app --reload

# Terminal 2: Frontend
cd smart-study-plus
yarn dev
```

---

## 📄 License

This project was developed for CS478 coursework.

