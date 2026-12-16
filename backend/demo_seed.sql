-- Synthetic events ONLY. Run against the new isolated demo project after migrations.
INSERT INTO active_events(id,title,theme,event_date,venue,description,total_seats,is_paid,fee_amount)
VALUES
('faculty-free-demo','TEDx Faculty Demo','Free registration and ticket','Faculty review','Demo auditorium','Synthetic demo event for registration and QR confirmation.',20,false,NULL),
('faculty-queue-demo','TEDx Queue Demo','One seat under contention','Faculty review','Demo auditorium','Reservation and waiting queue demonstration. Paid checkout is disabled until Stripe test credentials are configured.',1,true,'100');
UPDATE active_events SET reservation_seconds=60 WHERE id='faculty-queue-demo';
