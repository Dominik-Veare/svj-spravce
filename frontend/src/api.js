const API_BASE = '/api';

export async function fetchJson(url, options = {}) {
  const res = await fetch(`${API_BASE}${url}`, {
    headers: {
      'Content-Type': 'application/json',
      ...options.headers,
    },
    ...options,
  });
  const contentType = res.headers.get('content-type') || '';
  if (!res.ok) {
    let errorMsg = `Chyba serveru (${res.status})`;
    if (contentType.includes('application/json')) {
      try {
        const err = await res.json();
        if (err.detail) errorMsg = err.detail;
      } catch (e) {}
    } else {
      const text = await res.text();
      if (text && text.length < 200 && !text.includes('<!doctype') && !text.includes('<html')) {
        errorMsg = text;
      }
    }
    throw new Error(errorMsg);
  }
  if (!contentType.includes('application/json')) {
    throw new Error(`Server vrátil neočekávanou odpověď (místo JSON dat přišel HTML kód). Zkontrolujte, zda běží aktuální verze backendu na portu 8420.`);
  }
  return res.json();
}

// SVJ Info
export const getSVJ = () => fetchJson('/svj');
export const updateSVJ = (data) => fetchJson('/svj', { method: 'PUT', body: JSON.stringify(data) });
export const fetchAres = (ico) => fetchJson(`/ares/${ico}`);

// Byty & Osoby v bytech
export const getApartments = () => fetchJson('/apartments');
export const createApartment = (data) => fetchJson('/apartments', { method: 'POST', body: JSON.stringify(data) });
export const updateApartment = (id, data) => fetchJson(`/apartments/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const updateApartmentAccounts = (data) => fetchJson('/apartments/update-accounts', { method: 'POST', body: JSON.stringify(data) });
export const deleteApartment = (id) => fetchJson(`/apartments/${id}`, { method: 'DELETE' });
export const getResidents = () => fetchJson('/residents');
export const createResident = (data) => fetchJson('/residents', { method: 'POST', body: JSON.stringify(data) });
export const updateResident = (id, data) => fetchJson(`/residents/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteResident = (id, syncPersons = true) => fetchJson(`/residents/${id}?sync_persons_count=${syncPersons}`, { method: 'DELETE' });

// Dokumentace domu, schůze a usnesení SVJ
export const getDocuments = () => fetchJson('/documents');
export const createDocument = (data) => fetchJson('/documents', { method: 'POST', body: JSON.stringify(data) });
export const updateDocument = (id, data) => fetchJson(`/documents/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteDocument = (id) => fetchJson(`/documents/${id}`, { method: 'DELETE' });

// Předpisy
export const getPrescriptions = (year) => fetchJson(`/prescriptions/${year}`);
export const savePrescription = (data) => fetchJson('/prescriptions', { method: 'POST', body: JSON.stringify(data) });
export const saveSimplePrescription = (data) => fetchJson('/prescriptions/simple', { method: 'POST', body: JSON.stringify(data) });
// Smaže jednu změnu předpisu (záznam z `history`)
export const deletePrescription = (id) => fetchJson(`/prescriptions/${id}`, { method: 'DELETE' });

// Platby
export const getPayments = (year) => fetchJson(`/payments/${year}`);
export const createPayment = (data) => fetchJson('/payments', { method: 'POST', body: JSON.stringify(data) });
export const updatePayment = (id, data) => fetchJson(`/payments/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const quickPay = (data) => fetchJson('/payments/quick-pay', { method: 'POST', body: JSON.stringify(data) });
export const setIgnoreMonth = (data) => fetchJson('/payments/ignore-month', { method: 'POST', body: JSON.stringify(data) });
export const deletePayment = (id) => fetchJson(`/payments/${id}`, { method: 'DELETE' });

// Výdaje
export const moveExpensesToRepairFund = (ids) => fetchJson('/expenses/move-to-repair-fund', { method: 'POST', body: JSON.stringify({ ids }) });
export const getExpenses = (year) => fetchJson(year ? `/expenses?year=${year}` : '/expenses');
export const createExpense = (data) => fetchJson('/expenses', { method: 'POST', body: JSON.stringify(data) });
export const updateExpense = (id, data) => fetchJson(`/expenses/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteExpense = (id) => fetchJson(`/expenses/${id}`, { method: 'DELETE' });
export const markExpensesViaChairman = (ids) => fetchJson('/expenses/mark-via-chairman', { method: 'POST', body: JSON.stringify({ ids }) });
export const recordOverpayment = (id, data) => fetchJson(`/expenses/${id}/overpayment`, { method: 'POST', body: JSON.stringify(data) });
export const reimburseExpense = (id, data) => fetchJson(`/expenses/${id}/reimburse`, { method: 'POST', body: JSON.stringify(data) });

// Vyúčtování
// deliveryDate (RRRR-MM-DD, volitelně) = datum doručení vyúčtování → lhůta +4 měsíce
export const getSettlement = (year, deliveryDate) =>
  fetchJson(`/settlement/${year}${deliveryDate ? `?delivery_date=${encodeURIComponent(deliveryDate)}` : ''}`);

// Automatické účetnictví (Vyhláška č. 504/2002 Sb.)
export const getAccounting = (year, periodMode = 'to_date') => fetchJson(`/accounting/${year}?period_mode=${periodMode}`);
export const createManualAccountingEntry = (data) => fetchJson('/accounting/manual', { method: 'POST', body: JSON.stringify(data) });
export const updateManualAccountingEntry = (id, data) => fetchJson(`/accounting/manual/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteManualAccountingEntry = (id) => fetchJson(`/accounting/manual/${id}`, { method: 'DELETE' });
export const updateOpeningBalance = (data) => fetchJson('/accounting/opening-balance', { method: 'PUT', body: JSON.stringify(data) });
export const convertAccountingEntry = (data) => fetchJson('/accounting/convert-entry', { method: 'POST', body: JSON.stringify(data) });
export const resetAccountingData = () => fetchJson('/accounting/reset', { method: 'POST' });

// Banka – import výpisů
export const bankPreview = (data) => fetchJson('/bank/preview', { method: 'POST', body: JSON.stringify(data) });
export const bankConfirm = (data) => fetchJson('/bank/confirm', { method: 'POST', body: JSON.stringify(data) });
// Pravidla párování bankovních plateb
export const getBankRules = () => fetchJson('/bank/rules');
export const createBankRule = (data) => fetchJson('/bank/rules', { method: 'POST', body: JSON.stringify(data) });
export const updateBankRule = (id, data) => fetchJson(`/bank/rules/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteBankRule = (id) => fetchJson(`/bank/rules/${id}`, { method: 'DELETE' });
// { item, name?, priority?, match_by?, match_text?, include_amount?, save? } → { saved, rule }
export const bankRuleFromTransaction = (data) => fetchJson('/bank/rules/from-transaction', { method: 'POST', body: JSON.stringify(data) });

// Dashboard
export const getDashboard = () => fetchJson('/dashboard');

// Revize & Termíny
export const getInspectionTypes = () => fetchJson('/inspection-types');
export const createInspectionType = (data) => fetchJson('/inspection-types', { method: 'POST', body: JSON.stringify(data) });
export const updateInspectionType = (id, data) => fetchJson(`/inspection-types/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteInspectionType = (id) => fetchJson(`/inspection-types/${id}`, { method: 'DELETE' });
export const getInspectionsOverview = () => fetchJson('/inspections/overview');
export const getInspections = (typeId) => fetchJson(typeId ? `/inspections?type_id=${typeId}` : '/inspections');
export const getInspectionExpenseCandidates = () => fetchJson('/inspections/expense-candidates');
export const createInspection = (data) => fetchJson('/inspections', { method: 'POST', body: JSON.stringify(data) });
export const updateInspection = (id, data) => fetchJson(`/inspections/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteInspection = (id) => fetchJson(`/inspections/${id}`, { method: 'DELETE' });
export const resolveInspectionDefects = (id, data) => fetchJson(`/inspections/${id}/resolve-defects`, { method: 'POST', body: JSON.stringify(data) });

// Přílohy (soubory)
const readFileAsDataUrl = (file) => new Promise((resolve, reject) => {
  const reader = new FileReader();
  reader.onload = () => resolve(reader.result);
  reader.onerror = () => reject(reader.error);
  reader.readAsDataURL(file);
});
export const uploadAttachment = async (entityType, entityId, file) => {
  const dataUrl = await readFileAsDataUrl(file);
  return fetchJson('/attachments', {
    method: 'POST',
    body: JSON.stringify({
      entity_type: entityType,
      entity_id: entityId,
      filename: file.name,
      mime_type: file.type || 'application/octet-stream',
      data_base64: dataUrl,
    }),
  });
};
export const attachmentUrl = (id) => `${API_BASE}/attachments/${id}/download`;
export const deleteAttachment = (id) => fetchJson(`/attachments/${id}`, { method: 'DELETE' });

// Seed & Záloha
export const exportBackup = () => fetchJson('/backup/export');
export const getBackupStatus = () => fetchJson('/backup/status');
export const runBackup = () => fetchJson('/backup/run', { method: 'POST' });
export const setBackupSecondDir = (path) => fetchJson('/backup/second-dir', { method: 'PUT', body: JSON.stringify({ path }) });
export const importBackup = (data) => fetchJson('/backup/import', { method: 'POST', body: JSON.stringify(data) });

// Dlužníci a upomínky
// asOf (RRRR-MM-DD, volitelně) = datum, ke kterému se dluh počítá (výchozí dnes)
export const getDebts = (asOf) => fetchJson(`/debts${asOf ? `?as_of=${encodeURIComponent(asOf)}` : ''}`);
export const getDebtReminders = (apartmentId) =>
  fetchJson(apartmentId ? `/debt-reminders?apartment_id=${apartmentId}` : '/debt-reminders');
export const createDebtReminder = (data) => fetchJson('/debt-reminders', { method: 'POST', body: JSON.stringify(data) });
export const updateDebtReminder = (id, data) => fetchJson(`/debt-reminders/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteDebtReminder = (id) => fetchJson(`/debt-reminders/${id}`, { method: 'DELETE' });

// Připomínky při spuštění (co vyžaduje pozornost)
export const getAlerts = () => fetchJson('/alerts');

// QR Platba (SPAYD) – { spayd, svg, iban, iban_formatted, amount, vs, message, due_date, warnings, … }
export const getQrPrescription = (aptId, year, month) => fetchJson(`/qr/prescription/${aptId}/${year}/${month}`);
export const getQrSettlement = (year, aptId, deliveryDate) =>
  fetchJson(`/qr/settlement/${year}/${aptId}${deliveryDate ? `?delivery_date=${encodeURIComponent(deliveryDate)}` : ''}`);
export const getQrPayment = (aptId, amount, message) =>
  fetchJson(`/qr/payment?apartment_id=${aptId}&amount=${encodeURIComponent(amount)}${message ? `&message=${encodeURIComponent(message)}` : ''}`);

// Doručení vyúčtování (method: 'osobne' | 'email' | 'posta' | 'datova_schranka')
export const getSettlementDeliveries = (year) => fetchJson(`/settlement-deliveries/${year}`);
export const saveSettlementDelivery = (data) => fetchJson('/settlement-deliveries', { method: 'POST', body: JSON.stringify(data) });
export const deleteSettlementDelivery = (id) => fetchJson(`/settlement-deliveries/${id}`, { method: 'DELETE' });

// Kalendář povinností (status: 'done' | 'not_required' | 'note'; recurrence: 'none' | 'yearly' | 'months')
export const getObligations = (year) => fetchJson(`/obligations?year=${year}`);
export const getUpcomingObligations = (limit = 5) => fetchJson(`/obligations/upcoming?limit=${limit}`);
export const setObligationStatus = (data) => fetchJson('/obligations/status', { method: 'PUT', body: JSON.stringify(data) });
export const clearObligationStatus = (code, year) =>
  fetchJson(`/obligations/status?code=${encodeURIComponent(code)}&year=${year}`, { method: 'DELETE' });
export const createObligationCustom = (data) => fetchJson('/obligations/custom', { method: 'POST', body: JSON.stringify(data) });
export const updateObligationCustom = (id, data) => fetchJson(`/obligations/custom/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteObligationCustom = (id) => fetchJson(`/obligations/custom/${id}`, { method: 'DELETE' });
export const completeObligationCustom = (id, data) =>
  fetchJson(`/obligations/custom/${id}/done`, { method: 'POST', body: JSON.stringify(data || {}) });
export const undoObligationCustom = (id) => fetchJson(`/obligations/custom/${id}/undo`, { method: 'POST' });

// Shromáždění vlastníků / per rollam
export const getMeetings = (year) => fetchJson(`/meetings${year ? `?year=${year}` : ''}`);
export const getMeeting = (id) => fetchJson(`/meetings/${id}`);
export const createMeeting = (data) => fetchJson('/meetings', { method: 'POST', body: JSON.stringify(data) });
export const updateMeeting = (id, data) => fetchJson(`/meetings/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteMeeting = (id) => fetchJson(`/meetings/${id}`, { method: 'DELETE' });
export const createMeetingItem = (meetingId, data) =>
  fetchJson(`/meetings/${meetingId}/items`, { method: 'POST', body: JSON.stringify(data) });
export const updateMeetingItem = (id, data) => fetchJson(`/meeting-items/${id}`, { method: 'PUT', body: JSON.stringify(data) });
export const deleteMeetingItem = (id) => fetchJson(`/meeting-items/${id}`, { method: 'DELETE' });
export const moveMeetingItem = (id, direction) => fetchJson(`/meeting-items/${id}/move?direction=${direction}`, { method: 'POST' });
export const saveMeetingAttendance = (meetingId, entries) =>
  fetchJson(`/meetings/${meetingId}/attendance`, { method: 'PUT', body: JSON.stringify({ entries }) });
export const saveMeetingVotes = (itemId, votes) =>
  fetchJson(`/meeting-items/${itemId}/votes`, { method: 'PUT', body: JSON.stringify({ votes }) });
export const overrideMeetingItem = (itemId, result, note) =>
  fetchJson(`/meeting-items/${itemId}/override`, { method: 'PUT', body: JSON.stringify({ result, note }) });
export const closeMeeting = (id, data) => fetchJson(`/meetings/${id}/close`, { method: 'POST', body: JSON.stringify(data || {}) });
export const reopenMeeting = (id) => fetchJson(`/meetings/${id}/reopen`, { method: 'POST' });
export const createSubstituteMeeting = (id, data) =>
  fetchJson(`/meetings/${id}/substitute`, { method: 'POST', body: JSON.stringify(data || {}) });
