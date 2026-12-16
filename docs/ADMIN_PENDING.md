# Pending admin development — excluded from this implementation

The requested reservation/payment work must not change the existing admin dashboard UI, permissions, or workflows. The following remain separate future work, not implemented features:

- [ ] Live seat capacity and occupancy.
- [ ] Confirmed registration count.
- [ ] Active reservation count.
- [ ] Waiting queue visibility and ordering.
- [ ] Reservation expiry timestamps.
- [ ] Payment status and transaction references.
- [ ] Manual payment reconciliation, using authoritative provider status.
- [ ] Controlled reservation release with concurrency checks.
- [ ] Reservation-duration configuration UI.
- [ ] Occupancy-threshold configuration UI.
- [ ] Registration and payment reports.
- [ ] Administrative audit logs.

Future release/reconciliation actions must respect the same database capacity invariant and payment state machine as participant endpoints. Dashboard buttons must never directly overwrite payment state or bypass database allocation transactions.
