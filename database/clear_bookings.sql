-- =====================================================================
-- clear_bookings.sql
-- Deletes ALL ticket, payment and payment-method rows.
-- Does NOT touch users, movies, cinemas, halls, seats or showtimes.
-- Run inside the "cinema" database.
--
-- FK deletion order (child → parent):
--   PaymentMethod  →  Payment  (FK_PaymentMethod_Payment)
--   Ticket         →  Payment  (FK_Ticket_Payment, SET NULL on delete)
--   Ticket         (no children pointing to it)
--   Payment        (safe after Ticket rows cleared)
-- =====================================================================
USE [cinema];
GO

IF OBJECT_ID('dbo.Orders') IS NOT NULL THROW 50000,'Legacy reset disabled after upgrade.',1;
BEGIN TRANSACTION;

-- 1. PaymentMethod rows (child of Payment)
DELETE FROM dbo.PaymentMethod;

-- 2. Sever the Ticket → Payment link first (FK is SET NULL, but
--    we delete the Ticket rows entirely anyway)
--    Delete all tickets regardless of status.
DELETE FROM dbo.Ticket;

-- 3. Now Payment has no referencing rows — delete it
DELETE FROM dbo.Payment;

-- 4. Confirm counts (all should be 0)
SELECT
    (SELECT COUNT(*) FROM dbo.Ticket)        AS Tickets,
    (SELECT COUNT(*) FROM dbo.Payment)       AS Payments,
    (SELECT COUNT(*) FROM dbo.PaymentMethod) AS PaymentMethods;

-- If all three columns show 0, commit.  Otherwise ROLLBACK.
COMMIT TRANSACTION;

-- Optional: reset Payment IDENTITY counter to 1
-- (safe because no Ticket row references it any more)
DBCC CHECKIDENT ('dbo.Payment', RESEED, 0);
GO

PRINT 'clear_bookings.sql complete.';
GO
