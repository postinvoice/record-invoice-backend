CREATE OR REPLACE FUNCTION sales_data.monthly_product_sales(p_user_id integer, p_client_id integer)
 RETURNS TABLE(month text, product_name text, total_quantity integer)
 LANGUAGE sql
AS $function$
SELECT
  CASE
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '01' THEN 'Baisakh'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '02' THEN 'Jestha'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '03' THEN 'Ashar'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '04' THEN 'Shrawan'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '05' THEN 'Bhadra'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '06' THEN 'Asoj'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '07' THEN 'Kartik'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '08' THEN 'Mangsir'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '09' THEN 'Poush'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '10' THEN 'Magh'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '11' THEN 'Falgun'
    WHEN SPLIT_PART(i.bs_date, '-', 2) = '12' THEN 'Chaitra'
  END AS month,
  sp.name AS product_name,
  SUM(ip.quantity) AS total_quantity
FROM sales_data.invoice_product AS ip
JOIN sales_data.invoice AS i
  ON i.id = ip.invoice_id
JOIN sales_data.product AS sp
  ON ip.product_id = sp.id
WHERE i.user_id = p_user_id
  AND (p_client_id IS NULL OR i.client_id = p_client_id)
GROUP BY
  i.user_id,
  SPLIT_PART(i.bs_date, '-', 2),
  ip.product_id,
  sp.name,
  i.client_id
ORDER BY
  CAST(SPLIT_PART(i.bs_date, '-', 2) AS INTEGER),
  sp.name;
$function$
;
