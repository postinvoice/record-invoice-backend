DROP FUNCTION IF EXISTS sales_data.top_clients(integer, integer, text);

CREATE OR REPLACE FUNCTION sales_data.top_clients(p_user_id integer, p_organization_id integer, p_fiscal_year text)
 RETURNS TABLE(fiscal_year text, client_id integer, client_name text, total_sales numeric)
 LANGUAGE plpgsql
AS $function$
BEGIN
  RETURN QUERY
  SELECT
    inv.fiscal_year,
    c.id AS client_id,
    c.client_name,
    SUM(inv.total_amount) AS total_sales
  FROM sales_data.client c
  JOIN sales_data.invoice inv ON c.id = inv.client_id
  WHERE (p_organization_id IS NOT NULL AND (inv.organization_id = p_organization_id OR inv.port_id = p_organization_id)
         OR (p_organization_id IS NULL AND c.user_id = p_user_id))
    AND inv.fiscal_year = p_fiscal_year
  GROUP BY c.id, c.client_name, inv.fiscal_year
  ORDER BY total_sales DESC;
END;
$function$;
