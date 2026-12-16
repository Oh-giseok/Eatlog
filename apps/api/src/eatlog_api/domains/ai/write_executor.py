from dataclasses import replace

from fastapi import HTTPException

from ..booking import booking_writes as booking
from .write_schemas import validate_write_request


def _invoke_shared_service(account_id, mode, store_id, arguments, preview):
    proposal = validate_write_request(mode, arguments)
    if preview.get('action') != proposal.action:
        raise HTTPException(409, detail={'code': 'AI_WRITE_PREVIEW_MISMATCH'})
    if mode == 'customer' and store_id is None:
        contract = replace(booking.get_booking_write_contract(), demo_only=None)
        if proposal.action == 'create_reservation':
            return booking.get_create_reservation(contract)(account_id, proposal.request)
        if proposal.action == 'change_reservation':
            return booking.get_change_reservation(contract)(account_id, proposal.reservation_id, proposal.selection)
        if proposal.action == 'cancel_reservation':
            return booking.get_cancel_reservation(contract)(account_id, proposal.reservation_id)
        if proposal.action == 'submit_waitlist':
            return booking.get_submit_waitlist(contract)(account_id, proposal.request)
        if proposal.action == 'cancel_waitlist':
            return booking.get_cancel_waitlist(contract)(account_id, proposal.entry_id)
    if mode == 'merchant' and store_id is not None:
        from .. import store_waitlist_calls as waitlist
        from .. import store_reservation_writes as reservations

        account = {'id': account_id}
        if proposal.action == 'staff_cancel_reservation':
            return reservations.cancel_store_reservation(store_id, proposal.reservation_id, reservations.CancelReservationRequest(reason=proposal.reason), account)
        if proposal.action == 'staff_cancel_waitlist':
            return waitlist.cancel_waitlist_entry(store_id, proposal.entry_id, waitlist.StaffCancelRequest(reason=proposal.reason), account)
        if proposal.action == 'recall_waitlist':
            raise HTTPException(409, detail={'code':'WAITLIST_STATE_CONFLICT'})
        if proposal.action == 'call_waitlist':
            return waitlist.call_waitlist_entry(store_id, proposal.entry_id, waitlist.CallRequest(table_id=proposal.table_id), account)
        if proposal.action == 'admit_waitlist':
            return waitlist.admit_waitlist_entry(store_id, proposal.entry_id, account)
        if proposal.action == 'admit_reservation':
            table_id = (preview.get('before') or {}).get('table_id')
            if table_id is None:
                raise HTTPException(409, detail={'code': 'AI_WRITE_TABLE_REQUIRED'})
            return reservations.admit_reservation(store_id, proposal.reservation_id, reservations.AdmissionRequest(table_id=table_id), account)
    raise HTTPException(403, detail={'code': 'AI_WRITE_MODE_DENIED'})


def execute_approved_write(*args, **kwargs):
    raise HTTPException(403, detail={'code': 'AI_WRITE_DISABLED'})
