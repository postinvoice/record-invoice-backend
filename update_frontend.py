import os
import sys

base_dir = '/root/bipingaire/spms-frontend'

# 1. Update familyMenu.ts
menu_file = os.path.join(base_dir, 'src/layouts/familyMenu.ts')
with open(menu_file, 'r') as f:
    menu_content = f.read()

if 'Family Liabilities' not in menu_content:
    new_item = "{ name: 'Liabilities', icon: 'fas fa-hand-holding-dollar', route: '/family/liabilities' },"
    # Add to standalone
    menu_content = menu_content.replace(
        "{ name: 'Investments', icon: 'fas fa-chart-line', route: '/family/investments' },",
        "{ name: 'Investments', icon: 'fas fa-chart-line', route: '/family/investments' },\n    " + new_item
    )
    # Add to moreCategories -> Investments & Savings
    menu_content = menu_content.replace(
        "{ name: 'Investments List', icon: 'fas fa-chart-line', route: '/family/investments' },",
        "{ name: 'Investments List', icon: 'fas fa-chart-line', route: '/family/investments' },\n        " + new_item
    )
    with open(menu_file, 'w') as f:
        f.write(menu_content)


# 2. Update familyApi.ts
api_file = os.path.join(base_dir, 'src/services/api/family/familyApi.ts')
with open(api_file, 'r') as f:
    api_content = f.read()

if 'fetchFamilyLiabilities' not in api_content:
    liability_apis = """
// ---------------------------------------------------------------------------
// Liabilities
// ---------------------------------------------------------------------------

export interface FamilyLiability {
  id?: number;
  name: string;
  lender_name?: string;
  liability_type: 'loan' | 'payable' | 'tax' | 'other';
  principal_amount: number | string;
  interest_rate?: number | string;
  interest_type?: 'simple' | 'compound';
  interest_period?: 'daily' | 'monthly' | 'yearly';
  start_date?: string | null;
  due_date?: string | null;
  status?: 'active' | 'closed' | 'overdue';
  description?: string;
  is_private?: boolean;
  member?: number | null;
  family?: number | null;
  total_paid?: number | string;
  accrued_interest?: number | string;
  outstanding_balance?: number | string;
  created_at?: string;
  updated_at?: string;
}

export interface FamilyLiabilityPayment {
  id?: number;
  liability: number;
  amount: number | string;
  payment_date: string;
  payment_method: 'cash' | 'bank_transfer' | 'cheque' | 'mobile_banking' | 'other';
  note?: string;
  created_at?: string;
}

export async function fetchFamilyLiabilities(params?: {
  family?: number;
}): Promise<FamilyLiability[]> {
  const response = await api.get<FamilyLiability[]>('/family/liabilities/', { params });
  return response.data;
}

export async function createFamilyLiability(
  data: FamilyLiability | FamilyLiability[],
): Promise<FamilyLiability | FamilyLiability[]> {
  const response = await api.post<FamilyLiability | FamilyLiability[]>(
    '/family/liabilities/',
    data,
  );
  return response.data;
}

export async function updateFamilyLiability(
  id: number,
  data: Partial<FamilyLiability>,
): Promise<FamilyLiability> {
  const response = await api.patch<FamilyLiability>(`/family/liabilities/${id}/`, data);
  return response.data;
}

export async function deleteFamilyLiability(id: number): Promise<void> {
  await api.delete(`/family/liabilities/${id}/`);
}

export async function fetchFamilyLiabilityPayments(liabilityId: number): Promise<FamilyLiabilityPayment[]> {
  const response = await api.get<FamilyLiabilityPayment[]>(`/family/liabilities/${liabilityId}/payments/`);
  return response.data;
}

export async function createFamilyLiabilityPayment(liabilityId: number, data: FamilyLiabilityPayment): Promise<FamilyLiabilityPayment> {
  const response = await api.post<FamilyLiabilityPayment>(`/family/liabilities/${liabilityId}/payments/`, data);
  return response.data;
}
"""
    api_content += liability_apis
    with open(api_file, 'w') as f:
        f.write(api_content)
print("Updated frontend files.")
