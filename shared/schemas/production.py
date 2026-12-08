from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from shared.enums import OrderPriority, OrderStatus


class ProductionOrder(BaseModel):
    order_id: str = Field(min_length=1)

    product_type: str = Field(min_length=1)

    quantity: int = Field(gt=0)

    deadline: datetime

    priority: OrderPriority = OrderPriority.NORMAL

    status: OrderStatus = OrderStatus.PENDING


class ProductionOperation(BaseModel):
    operation_id: str = Field(min_length=1)

    order_id: str = Field(min_length=1)

    operation_type: str = Field(min_length=1)

    sequence: int = Field(ge=1)

    duration_minutes: float = Field(gt=0)

    compatible_machine_ids: list[str] = Field(min_length=1)


class ScheduleAssignment(BaseModel):
    operation_id: str

    order_id: str

    machine_id: str

    start_time: datetime

    end_time: datetime

    @model_validator(mode="after")
    def validate_schedule_times(self):
        if self.end_time <= self.start_time:
            raise ValueError("End time must be after start time.")

        return self


class ProductionSchedule(BaseModel):
    schedule_id: str

    assignments: list[ScheduleAssignment] = Field(default_factory=list)

    total_delay_minutes: float = Field(default=0, ge=0)
