-- Run in the selected database AFTER 04_payment.sql. Single transactional batch.
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET ANSI_WARNINGS ON;
SET ANSI_PADDING ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET ARITHABORT ON;
SET NUMERIC_ROUNDABORT OFF;
IF OBJECT_ID('dbo.Orders') IS NOT NULL RETURN;
IF COL_LENGTH('dbo.Payment','Reference') IS NULL
    THROW 50001,'Apply 04_payment.sql first',1;
BEGIN TRANSACTION;
ALTER TABLE dbo.Ticket DROP CONSTRAINT FK_Ticket_Session;
ALTER TABLE dbo.Ticket ADD CONSTRAINT FK_Ticket_Session FOREIGN KEY
 (CinemaID,HallNumber,ShowDate,StartTime) REFERENCES dbo.[Session]
 (CinemaID,HallNumber,ShowDate,StartTime);
ALTER TABLE dbo.[User] ADD Wallet decimal(14,2) NOT NULL DEFAULT 0 CHECK(Wallet>=0),
 AuthVersion int NOT NULL DEFAULT 0, Verified bit NOT NULL DEFAULT 0,
 PhoneVerified bit NOT NULL DEFAULT 0, TwoFactor bit NOT NULL DEFAULT 0;
ALTER TABLE dbo.Movie ADD PosterURL nvarchar(500), BannerURL nvarchar(500),
 TrailerURL nvarchar(500), PersianTitle nvarchar(150),
 MovieStatus varchar(20) NOT NULL DEFAULT 'NowShowing';
ALTER TABLE dbo.Seat ADD Enabled bit NOT NULL DEFAULT 1, Aisle bit NOT NULL DEFAULT 0,
 Extra decimal(10,2) NOT NULL DEFAULT 0 CHECK(Extra>=0);
EXEC(N'UPDATE dbo.Seat SET Extra=50000 WHERE SeatType=''VIP'';
 CREATE UNIQUE INDEX UX_VerifiedPhone ON dbo.[User](Phone) WHERE PhoneVerified=1 AND Phone IS NOT NULL;');
ALTER TABLE dbo.[Session] ADD ShowID int IDENTITY UNIQUE, Cancelled bit NOT NULL DEFAULT 0;
ALTER TABLE dbo.Cinema ADD CashMinutes int NOT NULL DEFAULT 30, GapMinutes int NOT NULL DEFAULT 15;
CREATE TABLE dbo.UserCinema(Username nvarchar(50) REFERENCES dbo.[User],CinemaID int REFERENCES dbo.Cinema,
 IsManager bit NOT NULL DEFAULT 0, PRIMARY KEY(Username,CinemaID));
CREATE TABLE dbo.DiscountCode(Code nvarchar(40) PRIMARY KEY, PercentOff int NOT NULL CHECK(PercentOff BETWEEN 1 AND 99),
 LimitAmount decimal(12,2) NOT NULL, MinAmount decimal(12,2) NOT NULL, Ends date NOT NULL,
 MaxUses int NOT NULL, PerUser int NOT NULL, CinemaID int REFERENCES dbo.Cinema, FilmID int REFERENCES dbo.Movie);
CREATE TABLE dbo.Orders(OrderID varchar(36) PRIMARY KEY, Username nvarchar(50) NOT NULL REFERENCES dbo.[User],
 CreatedAt datetime2 DEFAULT SYSDATETIME(),ExpiresAt datetime2 NOT NULL,
 Mode varchar(12) NOT NULL, State varchar(16) NOT NULL DEFAULT 'Reserved',
 Total decimal(14,2) NOT NULL, Discount decimal(14,2) NOT NULL DEFAULT 0,
 Coupon nvarchar(40) REFERENCES dbo.DiscountCode, GiftTo nvarchar(50) REFERENCES dbo.[User],
 Snack nvarchar(80), SnackAmount decimal(12,2) NOT NULL DEFAULT 0);
CREATE INDEX IX_OrderExpiry ON dbo.Orders(State,ExpiresAt);
ALTER TABLE dbo.Ticket ADD OrderID varchar(36) REFERENCES dbo.Orders,
 FinalPrice decimal(12,2), ReleasedAs varchar(20), CheckedAt datetime2, CheckedBy nvarchar(50);
EXEC(N'CREATE INDEX IX_TicketOrder ON dbo.Ticket(OrderID);
 UPDATE T SET FinalPrice=COALESCE(P.Amount,S.Price)
 FROM dbo.Ticket T JOIN dbo.[Session] S ON S.CinemaID=T.CinemaID AND S.HallNumber=T.HallNumber
 AND S.ShowDate=T.ShowDate AND S.StartTime=T.StartTime LEFT JOIN dbo.Payment P ON P.PaymentID=T.PaymentID;');
CREATE TABLE dbo.Attempt(Reference varchar(40) PRIMARY KEY, OrderID varchar(36) REFERENCES dbo.Orders,
 Amount decimal(14,2), Method varchar(25), Result varchar(20), Reason varchar(60), CreatedAt datetime2 DEFAULT SYSDATETIME());
CREATE TABLE dbo.Refund(QRCode nvarchar(80) PRIMARY KEY REFERENCES dbo.Ticket,
 Amount decimal(14,2) NOT NULL, CreatedAt datetime2 DEFAULT SYSDATETIME());
CREATE TABLE dbo.AuditLog(ID bigint IDENTITY PRIMARY KEY, Actor nvarchar(50), ActionName nvarchar(60),
 Detail nvarchar(500), CreatedAt datetime2 DEFAULT SYSDATETIME());
CREATE TABLE dbo.Notice(ID bigint IDENTITY PRIMARY KEY, Username nvarchar(50) REFERENCES dbo.[User],
 Body nvarchar(1000), CreatedAt datetime2 DEFAULT SYSDATETIME(), Sent bit NOT NULL DEFAULT 0,
 ReminderKey nvarchar(120));
CREATE UNIQUE INDEX UX_Reminder ON dbo.Notice(ReminderKey) WHERE ReminderKey IS NOT NULL;
CREATE TABLE dbo.Favorite(Username nvarchar(50) REFERENCES dbo.[User],FilmID int REFERENCES dbo.Movie,PRIMARY KEY(Username,FilmID));
CREATE TABLE dbo.Review(Username nvarchar(50) REFERENCES dbo.[User], FilmID int REFERENCES dbo.Movie,
 Score int CHECK(Score BETWEEN 1 AND 10), Body nvarchar(1000), Hidden bit DEFAULT 0,PRIMARY KEY(Username,FilmID));
CREATE TABLE dbo.Vote(Voter nvarchar(50) REFERENCES dbo.[User],Author nvarchar(50), FilmID int,
 FOREIGN KEY(Author,FilmID) REFERENCES dbo.Review,PRIMARY KEY(Voter,Author,FilmID));
CREATE TABLE dbo.Waitlist(Username nvarchar(50) REFERENCES dbo.[User], ShowID int REFERENCES dbo.[Session](ShowID),
 PRIMARY KEY(Username,ShowID));
CREATE TABLE dbo.CastMember(FilmID int REFERENCES dbo.Movie,FullName nvarchar(150), CharacterName nvarchar(100),
 PRIMARY KEY(FilmID,FullName));
INSERT dbo.CastMember(FilmID,FullName) SELECT FilmID,ActorLastName FROM dbo.MovieActor;
CREATE TABLE dbo.Support(ID bigint IDENTITY PRIMARY KEY, Username nvarchar(50) REFERENCES dbo.[User],
 Author nvarchar(50), Body nvarchar(1000),CreatedAt datetime2 DEFAULT SYSDATETIME());
CREATE TABLE dbo.Challenge(Username nvarchar(50) PRIMARY KEY REFERENCES dbo.[User], Purpose varchar(20),
 Digest varchar(128), ExpiresAt datetime2, Attempts int);
COMMIT;
