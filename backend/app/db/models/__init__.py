"""SQLAlchemy models.

Importing this package registers every model on ``Base.metadata`` so Alembic
autogenerate and ``create_all`` see them. Import new models here.
"""

from app.db.base import Base
from app.db.models.chunk import Chunk
from app.db.models.conversation import Conversation, Message
from app.db.models.document import Document
from app.db.models.eval_run import EvalRun
from app.db.models.feedback import Feedback
from app.db.models.grading import GradingItem, HumanGrade
from app.db.models.interview_report import InterviewReport
from app.db.models.interview_session import InterviewSession, Turn
from app.db.models.job_post import JobPost
from app.db.models.plan import Plan
from app.db.models.profile import Profile
from app.db.models.question import Question, Rubric
from app.db.models.quiz_session import QuizAnswer, QuizSession
from app.db.models.review_card import ReviewCard
from app.db.models.skill import SkillEvent, SkillState
from app.db.models.user import User

__all__ = [
    "Base",
    "Chunk",
    "Conversation",
    "Document",
    "EvalRun",
    "Feedback",
    "GradingItem",
    "HumanGrade",
    "InterviewReport",
    "InterviewSession",
    "JobPost",
    "Message",
    "Plan",
    "Profile",
    "Question",
    "QuizAnswer",
    "QuizSession",
    "ReviewCard",
    "Rubric",
    "SkillEvent",
    "SkillState",
    "Turn",
    "User",
]
