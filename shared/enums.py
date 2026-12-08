from enum import Enum


class AgentType(str, Enum):
    SUPERVISION = "supervision"
    PLANNING = "planning"
    RESOURCES = "resources"
    COORDINATOR = "coordinator"


class Severity(str, Enum):
    NORMAL = "normal"
    WARNING = "warning"
    CRITICAL = "critical"


class MachineStatus(str, Enum):
    AVAILABLE = "available"
    BUSY = "busy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class OrderPriority(str, Enum):
    NORMAL = "normal"
    HIGH = "high"
    URGENT = "urgent"


class OrderStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    DELAYED = "delayed"
    PAUSED = "paused"


class MessageType(str, Enum):
    ALERT = "alert"
    REQUEST = "request"
    PROPOSAL = "proposal"
    COUNTER_PROPOSAL = "counter_proposal"
    ACCEPT = "accept"
    REJECT = "reject"
    DECISION = "decision"
    ERROR = "error"


class ProposalStatus(str, Enum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    COUNTERED = "countered"


class ActionType(str, Enum):
    CONTINUE_PRODUCTION = "continue_production"
    REDUCE_SPEED = "reduce_speed"
    STOP_MACHINE = "stop_machine"
    REALLOCATE = "reallocate"
    RESCHEDULE = "reschedule"
    REQUEST_HUMAN_APPROVAL = "request_human_approval"


class DecisionStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXECUTED = "executed"
    FAILED = "failed"
