SELECT
    bi.id AS item_id,
    bi.booking_id,
    bi.traveler_id,
    bi.item_type,
    JSON_VALUE(
        CASE
            WHEN ISJSON(bi.flight_snapshot) = 1 THEN bi.flight_snapshot
            ELSE N'{}'
        END,
        '$.provider'
    ) AS provider,
    bi.line_total,
    bi.currency
FROM dbo.booking_items AS bi
WHERE bi.item_type = N'flight'
  AND JSON_VALUE(
        CASE
            WHEN ISJSON(bi.flight_snapshot) = 1 THEN bi.flight_snapshot
            ELSE N'{}'
        END,
        '$.provider'
      ) = N'travelpayouts'
ORDER BY bi.booking_id, bi.id;

SET XACT_ABORT ON;
BEGIN TRANSACTION;

DECLARE @AffectedBookingIds TABLE (booking_id INT NOT NULL);

DELETE bi
OUTPUT DELETED.booking_id INTO @AffectedBookingIds (booking_id)
FROM dbo.booking_items AS bi
WHERE bi.item_type = N'flight'
  AND JSON_VALUE(
        CASE
            WHEN ISJSON(bi.flight_snapshot) = 1 THEN bi.flight_snapshot
            ELSE N'{}'
        END,
        '$.provider'
      ) = N'travelpayouts';

UPDATE b
SET total_price = COALESCE(
    (
        SELECT SUM(remaining.line_total)
        FROM dbo.booking_items AS remaining
        WHERE remaining.booking_id = b.id
    ),
    CONVERT(DECIMAL(12, 2), 0)
)
FROM dbo.bookings AS b
WHERE b.id IN (SELECT DISTINCT booking_id FROM @AffectedBookingIds);

COMMIT TRANSACTION;

SELECT b.id AS booking_id, b.total_price
FROM dbo.bookings AS b
WHERE b.id IN (SELECT DISTINCT booking_id FROM @AffectedBookingIds)
ORDER BY b.id;
