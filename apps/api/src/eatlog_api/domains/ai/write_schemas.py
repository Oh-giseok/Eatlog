from typing import Annotated, Literal, Union
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from ..booking.customer_reservations import (
    ReservationRequest,
    TableSelection,
)
from ..booking.customer_waitlist import WaitlistRequest


class WriteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AIReservationRequest(ReservationRequest):
    model_config = ConfigDict(extra="forbid")


class AITableSelection(TableSelection):
    model_config = ConfigDict(extra="forbid")


class AIWaitlistRequest(WaitlistRequest):
    model_config = ConfigDict(extra="forbid")


class PrepareReservationCreate(WriteRequest):
    action: Literal["create_reservation"]
    request: AIReservationRequest


class PrepareReservationChange(WriteRequest):
    action: Literal["change_reservation"]
    reservation_id: UUID
    selection: AITableSelection


class PrepareReservationCancel(WriteRequest):
    action: Literal["cancel_reservation"]
    reservation_id: UUID


class PrepareWaitlistSubmit(WriteRequest):
    action: Literal["submit_waitlist"]
    request: AIWaitlistRequest


class PrepareWaitlistCancel(WriteRequest):
    action: Literal["cancel_waitlist"]
    entry_id: UUID


class PrepareWaitlistCall(WriteRequest):
    action: Literal["call_waitlist"]
    entry_id: UUID
    table_id: UUID


class PrepareWaitlistRecall(WriteRequest):
    action: Literal["recall_waitlist"]
    entry_id: UUID
    table_id: UUID


class PrepareWaitlistAdmission(WriteRequest):
    action: Literal["admit_waitlist"]
    entry_id: UUID


class PrepareStaffWaitlistCancel(WriteRequest):
    action: Literal["staff_cancel_waitlist"]
    entry_id: UUID
    reason: str = Field(min_length=1, max_length=500)


class PrepareStaffReservationCancel(WriteRequest):
    action: Literal["staff_cancel_reservation"]
    reservation_id: UUID
    reason: str = Field(min_length=1, max_length=500)


class PrepareReservationAdmission(WriteRequest):
    action: Literal["admit_reservation"]
    reservation_id: UUID


CustomerWriteRequest = Annotated[
    Union[
        PrepareReservationCreate,
        PrepareReservationChange,
        PrepareReservationCancel,
        PrepareWaitlistSubmit,
        PrepareWaitlistCancel,
    ],
    Field(discriminator="action"),
]


MerchantWriteRequest = Annotated[
    Union[
        PrepareWaitlistCall,
        PrepareWaitlistRecall,
        PrepareStaffReservationCancel,
        PrepareStaffWaitlistCancel,
        PrepareWaitlistAdmission,
        PrepareReservationAdmission,
    ],
    Field(discriminator="action"),
]


customer_write_adapter = TypeAdapter(CustomerWriteRequest)
merchant_write_adapter = TypeAdapter(MerchantWriteRequest)


def validate_write_request(
    mode: Literal["customer", "merchant"],
    arguments: dict,
):
    if mode == "customer":
        return customer_write_adapter.validate_python(arguments)

    if mode == "merchant":
        return merchant_write_adapter.validate_python(arguments)

    raise ValueError("Invalid AI WRITE mode")