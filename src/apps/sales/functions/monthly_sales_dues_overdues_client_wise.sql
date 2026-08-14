CREATE OR REPLACE FUNCTION sales_data.monthly_sales_dues_overdues_client_wise(p_fiscal_year text, p_user_id integer, p_client_id integer)
 RETURNS TABLE(fiscal_year text, user_id integer, nepali_month text, total_dues numeric, total_overdues numeric, total_sales numeric, paid_amount numeric, client_id integer)
 LANGUAGE sql
AS $function$
SELECT
    i.fiscal_year::text,
    i.user_id::int,

    CASE EXTRACT(MONTH FROM i.date)
        WHEN 4 THEN 'Baishakh'
        WHEN 5 THEN 'Jestha'
        WHEN 6 THEN 'Ashadh'
        WHEN 7 THEN 'Shrawan'
        WHEN 8 THEN 'Bhadra'
        WHEN 9 THEN 'Ashwin'
        WHEN 10 THEN 'Kartik'
        WHEN 11 THEN 'Mangsir'
        WHEN 12 THEN 'Poush'
        WHEN 1 THEN 'Magh'
        WHEN 2 THEN 'Falgun'
        WHEN 3 THEN 'Chaitra'
    END AS nepali_month,

    COALESCE(SUM(i.due_amount), 0)::numeric AS total_dues,

    COALESCE(SUM(
        CASE 
            WHEN i.invoice_status = 'OVERDUE' THEN i.due_amount
            ELSE 0
        END
    ), 0)::numeric AS total_overdues,

    COALESCE(SUM(i.total_amount), 0)::numeric AS total_sales,

    COALESCE(SUM(p.total_paid), 0)::numeric AS paid_amount,

    i.client_id::int

FROM sales_data.invoice i

LEFT JOIN (
    SELECT invoice_id, SUM(amount_paid) AS total_paid
    FROM sales_data.payment
    GROUP BY invoice_id
) p ON p.invoice_id = i.id

WHERE i.fiscal_year = p_fiscal_year
  AND i.user_id = p_user_id
  AND i.client_id = p_client_id   -- ✅ client filter added

GROUP BY 
    i.fiscal_year,
    i.user_id,
    nepali_month,
    i.client_id

ORDER BY 
    MIN(EXTRACT(MONTH FROM i.date));

$function$
;
