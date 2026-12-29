import React, { useState, useId } from 'react';
import Overlay from '../design/Overlay';
import {
  FileText,
  Users,
  Scale,
  Briefcase,
  Wrench,
  Landmark,
  FolderOpen,
  Plus,
  Edit3,
  Trash2,
  Save,
  Paperclip,
  Upload,
  ExternalLink,
  Printer,
  Star,
  Calendar,
  MapPin,
  Search
} from 'lucide-react';
import {
  getDocuments,
  createDocument,
  updateDocument,
  deleteDocument,
  getApartments,
  getSVJ,
  uploadAttachment,
  deleteAttachment,
  attachmentUrl
} from '../api';
import { toast } from '../ui/toast';
import { confirm } from '../ui/ConfirmDialog';
import { useApi, invalidate } from '../lib/useApi';
import { attachmentClickHandler } from '../lib/desktop';
import PageHeader from '../design/PageHeader';
import StatRow from '../design/StatRow';
import Notice from '../design/Notice';

export const DOC_CATEGORIES = {
  meetings: {
    id: 'meetings',
    label: 'Shromáždění & Schůze SVJ',
    shortLabel: 'Schůze & Zápisy',
    desc: 'Zápisy ze shromáždění vlastníků, pozvánky, prezenční listiny, usnesení a hlasování per rollam',
    icon: Users,
    badgeCls: 'text-fg-2'
  },
  bylaws: {
    id: 'bylaws',
    label: 'Stanovy & Domovní řád',
    shortLabel: 'Stanovy & Řád',
    desc: 'Zakládací dokumenty SVJ, stanovy, domovní řád, prohlášení vlastníka budovy, výpis z rejstříku',
    icon: Scale,
    badgeCls: 'text-fg-2'
  },
  contracts: {
    id: 'contracts',
    label: 'Smlouvy & Dodavatelé',
    shortLabel: 'Smlouvy',
    desc: 'Smlouvy na energie, vodné a stočné, pojištění domu, bankovní účet, servisní smlouvy',
    icon: Briefcase,
    badgeCls: 'text-fg-2'
  },
  technical: {
    id: 'technical',
    label: 'Technická dokumentace & Plány',
    shortLabel: 'Technická dok.',
    desc: 'Stavební plány, pasport budovy, PENB, dokumentace střechy, stoupaček a záruční listy',
    icon: Wrench,
    badgeCls: 'text-fg-2'
  },
  official: {
    id: 'official',
    label: 'Úřady, Katastr & Korespondence',
    shortLabel: 'Úřady & Katastr',
    desc: 'Korespondence s katastrálním úřadem, finančním úřadem, obcí a rejstříkovým soudem',
    icon: Landmark,
    badgeCls: 'text-fg-2'
  },
  other: {
    id: 'other',
    label: 'Ostatní dokumentace domu',
    shortLabel: 'Ostatní',
    desc: 'Ostatní zápisy, předávací protokoly, plné moci a interní poznámky k domu',
    icon: FolderOpen,
    badgeCls: 'text-fg-2'
  }
};

const EMPTY_LIST = [];
const EMPTY_COUNTS = { total: 0, meetings: 0, contracts: 0, bylaws: 0, technical: 0, important: 0 };

export default function DocumentsView() {
  const docsTableCaptionId = useId();

  const [categoryFilter, setCategoryFilter] = useState('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [msg, setMsg] = useState('');
  const [errorMsg, setErrorMsg] = useState('');

  // Modal pro přidání / úpravu dokumentu nebo zápisu ze schůze
  const [docModal, setDocModal] = useState(null);
  const [isNewDoc, setIsNewDoc] = useState(false);
  const [pendingFile, setPendingFile] = useState(null);
  const [savingDoc, setSavingDoc] = useState(false);
  const [uploadingForDocId, setUploadingForDocId] = useState(null);

  // Modal pro tisk / náhled zápisu ze schůze nebo dokumentu
  const [printDoc, setPrintDoc] = useState(null);

  const { data: loaded } = useApi(
    'documents',
    async () => {
      const [docsRes, aptsRes, svjRes] = await Promise.all([getDocuments(), getApartments(), getSVJ()]);
      return { docsRes, aptsRes, svjRes };
    },
    [],
    { onError: (err) => setErrorMsg(`Chyba při načítání dokumentace: ${err.message}`) }
  );
  const docs = loaded?.docsRes?.documents || EMPTY_LIST;
  const counts = loaded?.docsRes?.counts || EMPTY_COUNTS;
  const apartments = loaded?.aptsRes?.apartments || EMPTY_LIST;
  const svj = loaded?.svjRes ?? null;

  // Po zápisu přenačíst dokumentaci
  const loadData = () => invalidate('documents');

  const handleOpenNewMeeting = () => {
    const today = new Date().toISOString().slice(0, 10);
    const year = today.slice(0, 4);
    const defaultAttendees = apartments
      .map(a => `Byt č. ${a.unit_number} (${a.owner_name} – podíl ${a.share_percent} %)`)
      .join(', ');

    setIsNewDoc(true);
    setPendingFile(null);
    setDocModal({
      title: `Zápis ze shromáždění vlastníků jednotek konaného dne ${today}`,
      category: 'meetings',
      doc_date: today,
      doc_number: `ZÁPIS-${year}/01`,
      apartment_id: '',
      meeting_location: svj?.address || 'Společné prostory domu',
      meeting_attendees: defaultAttendees,
      meeting_agenda: '1. Zahájení a kontrola usnášeníschopnosti\n2. Schválení účetní závěrky a hospodaření domu\n3. Plán oprav a údržby společných částí domu\n4. Výše záloh na služby a příspěvků do fondu oprav\n5. Různé a diskuse',
      meeting_resolution: '',
      valid_until: '',
      important: 1
    });
  };

  const handleOpenNewDocument = (defaultCat = 'contracts') => {
    const today = new Date().toISOString().slice(0, 10);
    setIsNewDoc(true);
    setPendingFile(null);
    setDocModal({
      title: '',
      category: defaultCat,
      doc_date: today,
      doc_number: '',
      apartment_id: '',
      meeting_location: '',
      meeting_attendees: '',
      meeting_agenda: '',
      meeting_resolution: '',
      valid_until: '',
      important: 0
    });
  };

  const handleOpenEditDoc = (doc) => {
    setIsNewDoc(false);
    setPendingFile(null);
    setDocModal({
      ...doc,
      apartment_id: doc.apartment_id || '',
      valid_until: doc.valid_until || '',
      important: doc.important ? 1 : 0
    });
  };

  const handleSaveDoc = async (e) => {
    e.preventDefault();
    try {
      setSavingDoc(true);
      const payload = {
        ...docModal,
        apartment_id: docModal.apartment_id ? Number(docModal.apartment_id) : null,
        valid_until: docModal.valid_until || null,
        important: docModal.important ? 1 : 0
      };

      let savedId = docModal.id;
      if (isNewDoc) {
        const res = await createDocument(payload);
        savedId = res.id;
      } else {
        await updateDocument(docModal.id, payload);
      }

      if (pendingFile && savedId) {
        await uploadAttachment('document', savedId, pendingFile);
      }

      setMsg(isNewDoc ? `Dokument „${payload.title}“ byl úspěšně uložen.` : `Dokument „${payload.title}“ byl aktualizován.`);
      setDocModal(null);
      setPendingFile(null);
      setTimeout(() => setMsg(''), 4000);
      loadData();
    } catch (err) {
      toast.error(`Chyba při ukládání dokumentu: ${err.message}`);
    } finally {
      setSavingDoc(false);
    }
  };

  const handleDeleteDoc = async (doc) => {
    if (!(await confirm({ title: 'Smazat dokument', message: `Opravdu chcete smazat dokument „${doc.title}“ včetně přiložených souborů?`, confirmLabel: 'Smazat', danger: true }))) return;
    try {
      await deleteDocument(doc.id);
      setMsg(`Dokument „${doc.title}“ byl smazán.`);
      setTimeout(() => setMsg(''), 4000);
      loadData();
    } catch (err) {
      toast.error(`Chyba při mazání dokumentu: ${err.message}`);
    }
  };

  const handleDirectUpload = async (docId, file) => {
    if (!file) return;
    try {
      setUploadingForDocId(docId);
      await uploadAttachment('document', docId, file);
      setMsg(`Příloha „${file.name}“ byla nahrána k dokumentu.`);
      setTimeout(() => setMsg(''), 4000);
      loadData();
    } catch (err) {
      toast.error(`Chyba při nahrávání přílohy: ${err.message}`);
    } finally {
      setUploadingForDocId(null);
    }
  };

  const handleRemoveAttachment = async (att) => {
    if (!(await confirm({ title: 'Odebrat přílohu', message: `Odebrat přílohu „${att.file_name}“?`, confirmLabel: 'Odebrat', danger: true }))) return;
    try {
      await deleteAttachment(att.id);
      setMsg(`Příloha „${att.file_name}“ byla odebrána.`);
      setTimeout(() => setMsg(''), 4000);
      loadData();
    } catch (err) {
      toast.error(`Chyba při mazání přílohy: ${err.message}`);
    }
  };

  const filteredDocs = docs.filter((d) => {
    if (categoryFilter !== 'all' && d.category !== categoryFilter) return false;
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      const hay = [
        d.title,
        d.doc_number,
        d.meeting_agenda,
        d.meeting_resolution,
        d.meeting_attendees,
        d.meeting_location
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const totalAttachments = docs.reduce((sum, d) => sum + ((d.attachments || []).length), 0);

  return (
    <div className="space-y-6">
      {msg && <Notice kind="ok" className="no-print" onClose={() => setMsg('')}>{msg}</Notice>}
      {errorMsg && <Notice kind="bad" className="no-print" onClose={() => setErrorMsg('')}>{errorMsg}</Notice>}

      <div className="no-print">
        <PageHeader
          title="Dokumenty"
          meta="Zápisy ze schůzí a shromáždění, stanovy, smlouvy s dodavateli a technická dokumentace domu včetně příloh"
          actions={
            <>
              <button type="button" onClick={() => handleOpenNewDocument('contracts')} className="btn">
                Přidat dokument
              </button>
              <button type="button" onClick={handleOpenNewMeeting} className="btn btn-primary">
                <Plus className="w-4 h-4" /> Nový zápis ze schůze
              </button>
            </>
          }
        />
        <StatRow
          items={[
            { label: 'Celkem záznamů', value: counts.total, note: 'dokumenty a zápisy' },
            { label: 'Schůze a shromáždění', value: counts.meetings, note: 'zápisy, usnesení, hlasování' },
            { label: 'Smlouvy a stanovy', value: (counts.contracts || 0) + (counts.bylaws || 0), note: 'stanovy, pojistné, dodavatelé' },
            { label: 'Uložené přílohy', value: totalAttachments, note: 'PDF, skeny a přílohy' },
          ]}
        />
      </div>

      {/* Filtry kategorií a vyhledávání */}
      <div className="no-print space-y-3">
        <div className="flex flex-col md:flex-row justify-between items-stretch md:items-center gap-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={() => setCategoryFilter('all')}
              className={`chip ${categoryFilter === 'all' ? 'is-active' : ''}`}
            >
              Vše ({docs.length})
            </button>
            {Object.values(DOC_CATEGORIES).map((cat) => {
              const catCount = docs.filter((d) => d.category === cat.id).length;
              const active = categoryFilter === cat.id;
              return (
                <button
                  key={cat.id}
                  type="button"
                  onClick={() => setCategoryFilter(cat.id)}
                  className={`chip ${active ? 'is-active' : ''}`}
                >
                  <span>{cat.shortLabel}</span>
                  <span className={`text-2xs tabular-nums ${active ? '' : 'text-fg-3'}`}>
                    {catCount}
                  </span>
                </button>
              );
            })}
          </div>

          <div className="relative min-w-[240px]">
            <Search className="w-4 h-4 text-fg-3 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Hledat v názvech, usneseních, programech..."
              className="w-full pl-9 pr-3 py-1.5 text-xs border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
            />
          </div>
        </div>
      </div>

      {/* Přehledové karty dokumentů a zápisů ze schůzí */}
      <div className="no-print space-y-4">
        {filteredDocs.length === 0 ? (
          <div className="bg-surface border border-line rounded-md p-10 text-center space-y-3">
            <FileText className="w-10 h-10 text-line-strong mx-auto" />
            <div className="text-sm font-semibold text-fg-2">
              V této kategorii zatím nejsou žádné dokumenty ani zápisy ze schůzí
            </div>
            <p className="text-xs text-fg-3 max-w-md mx-auto">
              Přidejte zápis ze shromáždění vlastníků, stanovy SVJ, pojistnou smlouvu domu nebo stavební dokumentaci a připojte k nim naskenované PDF soubory.
            </p>
          </div>
        ) : (
          filteredDocs.map((doc) => {
            const catMeta = DOC_CATEGORIES[doc.category] || DOC_CATEGORIES.other;
            const CatIcon = catMeta.icon;
            const isMeeting = doc.category === 'meetings';

            return (
              <div
                key={doc.id}
                className={`bg-surface border rounded-md p-5  transition-all ${
                  doc.important ? 'border-accent/30 ring-1 ring-accent/40' : 'border-line hover:border-line-strong'
                }`}
              >
                <div className="flex flex-col md:flex-row justify-between items-start gap-3">
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className={`inline-flex items-center gap-1 text-2xs ${catMeta.badgeCls}`}>
                        <CatIcon className="w-3 h-3" />
                        {catMeta.label}
                      </span>

                      <span className="inline-flex items-center gap-1 text-xs font-semibold text-fg-2 bg-surface-3 px-2 py-0.5 rounded-md">
                        <Calendar className="w-3 h-3 text-fg-3" />
                        {doc.doc_date}
                      </span>

                      {doc.doc_number && (
                        <span className="font-mono text-2xs font-semibold text-fg-2 bg-surface-3 px-2 py-0.5 rounded-md border border-line">
                          Č. dok.: {doc.doc_number}
                        </span>
                      )}

                      {doc.unit_number && (
                        <span className="text-2xs font-semibold text-accent bg-accent-soft px-2 py-0.5 rounded-md border border-accent/30">
                          Byt č. {doc.unit_number}
                        </span>
                      )}

                      {doc.important ? (
                        <span className="status text-2xs font-medium text-warn">
                          <Star className="w-3 h-3 fill-warn text-warn" /> Důležité / Připnuté
                        </span>
                      ) : null}
                    </div>

                    <h3
                      onClick={() => handleOpenEditDoc(doc)}
                      className="text-base font-semibold text-fg hover:text-accent cursor-pointer transition-colors"
                    >
                      {doc.title}
                    </h3>

                    {(doc.meeting_location || doc.valid_until) && (
                      <div className="flex flex-wrap items-center gap-4 text-xs text-fg-3">
                        {doc.meeting_location && (
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="w-3.5 h-3.5 text-fg-3" />
                            Místo / subjekt: <strong className="text-fg-2">{doc.meeting_location}</strong>
                          </span>
                        )}
                        {doc.valid_until && (
                          <span>
                            Platnost do: <strong className="text-fg-2">{doc.valid_until}</strong>
                          </span>
                        )}
                      </div>
                    )}
                  </div>

                  {/* Akční tlačítka */}
                  <div className="flex items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => setPrintDoc(doc)}
                      className="btn inline-flex"
                      title="Tisk zápisu ze schůze nebo karty dokumentu"
                    >
                      <Printer className="w-3.5 h-3.5" /> Tisk / PDF
                    </button>
                    <button
                      type="button"
                      onClick={() => handleOpenEditDoc(doc)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold text-accent bg-accent-soft hover:bg-accent-soft rounded-md transition-colors"
                      title="Upravit záznam"
                    >
                      <Edit3 className="w-3.5 h-3.5" /> Upravit
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteDoc(doc)}
                      className="icon-btn is-danger"
                      title="Smazat záznam"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>

                {/* Detaily schůze / dokumentu */}
                <div className="mt-4 grid grid-cols-1 lg:grid-cols-2 gap-3 text-xs">
                  {doc.meeting_attendees && (
                    <div className="lg:col-span-2 bg-surface-2 p-3 rounded-md border border-line/80">
                      <div className="font-semibold text-fg-2 mb-0.5">
                        {isMeeting ? 'Přítomní vlastníci / Účastníci schůze:' : 'Smluvní strany / Dotčené osoby:'}
                      </div>
                      <div className="text-fg-2 whitespace-pre-line">{doc.meeting_attendees}</div>
                    </div>
                  )}

                  {doc.meeting_agenda && (
                    <div className="bg-surface-2 p-3 rounded-md border border-line/80">
                      <div className="font-semibold text-fg-2 mb-1">
                        {isMeeting ? 'Program schůze / Projednávané body:' : 'Obsah dokumentu / Předmět smlouvy:'}
                      </div>
                      <div className="text-fg-2 whitespace-pre-line leading-relaxed">{doc.meeting_agenda}</div>
                    </div>
                  )}

                  {doc.meeting_resolution && (
                    <div className="bg-accent-soft/50 p-3 rounded-md border border-accent/30">
                      <div className="font-semibold text-accent mb-1">
                        {isMeeting ? 'Přijaté usnesení / Výsledek hlasování:' : 'Klíčová ujednání / Poznámka:'}
                      </div>
                      <div className="text-accent whitespace-pre-line leading-relaxed font-medium">
                        {doc.meeting_resolution}
                      </div>
                    </div>
                  )}
                </div>

                {/* Přiložené soubory (PDF, skeny, Word, Excel) */}
                <div className="mt-4 pt-3 border-t border-line flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-2xs font-semibold text-fg-3 flex items-center gap-1">
                      <Paperclip className="w-3.5 h-3.5 text-accent" />
                      Přílohy ({(doc.attachments || []).length}):
                    </span>

                    {(doc.attachments || []).length === 0 ? (
                      <span className="text-xs text-fg-3 italic">Žádný přiložený soubor</span>
                    ) : (
                      (doc.attachments || []).map((att) => (
                        <div
                          key={att.id}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md bg-surface-3 hover:bg-accent-soft border border-line text-xs font-medium text-fg transition-colors"
                        >
                          <a
                            href={attachmentUrl(att.id)}
                            target="_blank"
                            rel="noreferrer"
                            onClick={attachmentClickHandler(att.id, (err) => toast.error(`Přílohu nelze otevřít: ${err.message || err}`))}
                            className="inline-flex items-center gap-1 hover:text-accent hover:underline"
                          >
                            <ExternalLink className="w-3 h-3 text-accent" />
                            <span>{att.file_name}</span>
                          </a>
                          <button
                            type="button"
                            onClick={() => handleRemoveAttachment(att)}
                            className="text-fg-3 hover:text-bad ml-1"
                            title="Odebrat přílohu"
                          >
                            ✕
                          </button>
                        </div>
                      ))
                    )}
                  </div>

                  <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-surface-3 hover:bg-accent-soft text-fg-2 hover:text-accent border border-line text-xs font-semibold cursor-pointer transition-colors shrink-0">
                    <Upload className="w-3.5 h-3.5 text-accent" />
                    <span>{uploadingForDocId === doc.id ? 'Nahrávám...' : '+ Připojit soubor (PDF / Sken)'}</span>
                    <input
                      type="file"
                      accept=".pdf,.jpg,.jpeg,.png,.doc,.docx,.xls,.xlsx,.txt"
                      className="hidden"
                      disabled={uploadingForDocId === doc.id}
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        if (f) handleDirectUpload(doc.id, f);
                        e.target.value = '';
                      }}
                    />
                  </label>
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Souhrnná tabulka rejstříku dokumentů (Responsive Table) */}
      {filteredDocs.length > 0 && (
        <div className="no-print panel p-6 space-y-3">
          <h2 className="text-sm font-semibold text-fg">
            Rychlý rejstřík dokumentace domu ({filteredDocs.length})
          </h2>
          <div
            className="overflow-x-auto max-w-full rounded-md border border-line"
            tabIndex={0}
            role="region"
            aria-labelledby={docsTableCaptionId}
          >
            <table className="w-full text-left border-collapse text-xs">
              <caption id={docsTableCaptionId} className="sr-only">
                Rejstřík dokumentace domu a zápisů ze schůzí SVJ
              </caption>
              <thead className="sticky top-0 z-10 bg-surface-2 text-fg-2 font-semibold text-2xs border-b border-line">
                <tr>
                  <th scope="col" className="py-2.5 px-3 sticky left-0 z-20 bg-surface-2">Název dokumentu / schůze</th>
                  <th scope="col" className="py-2.5 px-3">Kategorie</th>
                  <th scope="col" className="py-2.5 px-3">Datum</th>
                  <th scope="col" className="py-2.5 px-3">Číslo dok.</th>
                  <th scope="col" className="py-2.5 px-3 text-center">Přílohy</th>
                  <th scope="col" className="py-2.5 px-3 text-right">Akce</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {filteredDocs.map((doc) => {
                  const catMeta = DOC_CATEGORIES[doc.category] || DOC_CATEGORIES.other;
                  return (
                    <tr
                      key={doc.id}
                      onClick={() => handleOpenEditDoc(doc)}
                      className="hover:bg-accent-soft/40 cursor-pointer transition-colors"
                    >
                      <th scope="row" className="py-2.5 px-3 font-semibold text-fg sticky left-0 z-10 bg-surface">
                        {doc.title}
                      </th>
                      <td className="py-2.5 px-3 whitespace-nowrap">
                        <span className={`text-2xs ${catMeta.badgeCls}`}>
                          {catMeta.shortLabel}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 whitespace-nowrap text-fg-2">{doc.doc_date}</td>
                      <td className="py-2.5 px-3 font-mono text-fg-2">{doc.doc_number || '—'}</td>
                      <td className="py-2.5 px-3 text-center">{(doc.attachments || []).length}</td>
                      <td className="py-2.5 px-3 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          onClick={() => setPrintDoc(doc)}
                          className="p-1 text-fg-3 hover:text-accent mr-1"
                          title="Tisk"
                        >
                          <Printer className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleOpenEditDoc(doc)}
                          className="p-1 text-fg-3 hover:text-accent mr-1"
                          title="Upravit"
                        >
                          <Edit3 className="w-4 h-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleDeleteDoc(doc)}
                          className="p-1 text-fg-3 hover:text-bad"
                          title="Smazat"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Modal: Přidat / Upravit dokument nebo zápis ze schůze */}
      {docModal && (
        <Overlay onClose={() => setDocModal(null)} label="Dokument" className="no-print flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-2xl w-full p-6 border border-line my-8">
            <div className="flex justify-between items-center mb-4 pb-2 border-b border-line">
              <h3 className="text-lg font-semibold text-fg">
                {isNewDoc
                  ? docModal.category === 'meetings'
                    ? 'Nový zápis ze schůze / shromáždění SVJ'
                    : 'Přidat dokument do evidence domu'
                  : `Úprava záznamu: ${docModal.title}`}
              </h3>
              <button onClick={() => setDocModal(null)} className="icon-btn" aria-label="Zavřít">✕</button>
            </div>

            <form onSubmit={handleSaveDoc} className="space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2">
                  <label className="block font-semibold text-fg-2 mb-1">Kategorie dokumentu</label>
                  <select
                    value={docModal.category}
                    onChange={(e) => setDocModal({ ...docModal, category: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 bg-surface font-medium"
                  >
                    {Object.values(DOC_CATEGORIES).map((cat) => (
                      <option key={cat.id} value={cat.id}>
                        {cat.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Datum konání / vydání *</label>
                  <input
                    type="date"
                    value={docModal.doc_date}
                    onChange={(e) => setDocModal({ ...docModal, doc_date: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                    required
                  />
                </div>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">Název dokumentu nebo schůze *</label>
                <input
                  type="text"
                  value={docModal.title}
                  onChange={(e) => setDocModal({ ...docModal, title: e.target.value })}
                  placeholder="např. Zápis ze shromáždění vlastníků č. 1/2026 nebo Pojistná smlouva domu"
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-medium"
                  required
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Číslo dokumentu / smlouvy</label>
                  <input
                    type="text"
                    value={docModal.doc_number || ''}
                    onChange={(e) => setDocModal({ ...docModal, doc_number: e.target.value })}
                    placeholder="např. ZÁPIS-2026/01"
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 font-mono"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1">
                    {docModal.category === 'meetings' ? 'Místo konání schůze' : 'Smluvní partner / Úřad'}
                  </label>
                  <input
                    type="text"
                    value={docModal.meeting_location || ''}
                    onChange={(e) => setDocModal({ ...docModal, meeting_location: e.target.value })}
                    placeholder={docModal.category === 'meetings' ? 'Společné prostory domu' : 'např. dodavatel elektřiny'}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>

                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Vazba na byt (volitelné)</label>
                  <select
                    value={docModal.apartment_id}
                    onChange={(e) => setDocModal({ ...docModal, apartment_id: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40 bg-surface"
                  >
                    <option value="">Společné pro celý dům SVJ</option>
                    {apartments.map((a) => (
                      <option key={a.id} value={a.id}>
                        Byt č. {a.unit_number} ({a.owner_name})
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">
                  {docModal.category === 'meetings'
                    ? 'Přítomní vlastníci / Účastníci a jejich spoluvlastnické podíly'
                    : 'Smluvní strany / Dotčené osoby'}
                </label>
                <textarea
                  rows={2}
                  value={docModal.meeting_attendees || ''}
                  onChange={(e) => setDocModal({ ...docModal, meeting_attendees: e.target.value })}
                  placeholder="Seznam přítomných vlastníků..."
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div>
                <label className="block font-semibold text-fg-2 mb-1">
                  {docModal.category === 'meetings'
                    ? 'Program schůze a průběh jednání'
                    : 'Obsah dokumentu / Předmět smlouvy / Popis'}
                </label>
                <textarea
                  rows={4}
                  value={docModal.meeting_agenda || ''}
                  onChange={(e) => setDocModal({ ...docModal, meeting_agenda: e.target.value })}
                  placeholder="Body jednání nebo klíčové informace z dokumentu..."
                  className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div>
                <label className="block font-semibold text-accent mb-1">
                  {docModal.category === 'meetings'
                    ? 'Přijatá usnesení a výsledky hlasování (PRO / PROTI / ZDRŽEL SE)'
                    : 'Důležitá ujednání / Závěry / Poznámka'}
                </label>
                <textarea
                  rows={3}
                  value={docModal.meeting_resolution || ''}
                  onChange={(e) => setDocModal({ ...docModal, meeting_resolution: e.target.value })}
                  placeholder="např. Usnesení č. 1: Shromáždění vlastníků schvaluje účetní závěrku za rok 2025 jednomyslně (100 % hlasů PRO)."
                  className="w-full px-3 py-2 border border-accent/30 bg-accent-soft/30 rounded-md focus:ring-2 focus:ring-accent/40"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 items-center pt-1">
                <div>
                  <label className="block font-semibold text-fg-2 mb-1">Platnost smlouvy / dokumentu do (volitelné)</label>
                  <input
                    type="date"
                    value={docModal.valid_until || ''}
                    onChange={(e) => setDocModal({ ...docModal, valid_until: e.target.value })}
                    className="w-full px-3 py-2 border border-line-strong rounded-md focus:ring-2 focus:ring-accent/40"
                  />
                </div>

                <div className="pt-4">
                  <label className="inline-flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={Boolean(docModal.important)}
                      onChange={(e) => setDocModal({ ...docModal, important: e.target.checked ? 1 : 0 })}
                      className="rounded border-line-strong text-accent focus:ring-accent/40"
                    />
                    <span className="font-semibold text-fg">
                      Označit jako klíčový / připnutý dokument na začátek seznamu
                    </span>
                  </label>
                </div>
              </div>

              {/* Přiložení souboru rovnou při vytváření/úpravě */}
              <div className="p-3 rounded-md bg-surface-2 border border-line flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2">
                <div>
                  <div className="font-semibold text-fg flex items-center gap-1.5">
                    <Paperclip className="w-4 h-4 text-accent" />
                    Přiložit soubor (PDF zápis, sken prezenční listiny, smlouva)
                  </div>
                  <div className="text-2xs text-fg-3">
                    Soubor se uloží do lokálního archivu domu v <code className="bg-surface px-1 rounded">archiv/document/</code>
                  </div>
                </div>
                <input
                  type="file"
                  accept=".pdf,.jpg,.jpeg,.png,.doc,.docx,.xls,.xlsx,.txt"
                  onChange={(e) => setPendingFile(e.target.files?.[0] || null)}
                  className="text-xs text-fg-2 file:mr-2 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-accent-solid file:text-white hover:file:bg-accent-solid-hover"
                />
              </div>

              <div className="flex justify-end gap-2 pt-4 border-t border-line">
                <button
                  type="button"
                  onClick={() => setDocModal(null)}
                  className="btn"
                >
                  Zrušit
                </button>
                <button
                  type="submit"
                  disabled={savingDoc}
                  className="btn btn-primary"
                >
                  <Save className="w-4 h-4" />
                  {savingDoc ? 'Ukládám...' : 'Uložit záznam'}
                </button>
              </div>
            </form>
          </div>
        </Overlay>
      )}

      {/* Tiskový náhled zápisu ze schůze / dokumentu */}
      {printDoc && (
        <Overlay onClose={() => setPrintDoc(null)} label="Tiskový náhled dokumentu" className="flex items-center justify-center p-4">
          <div className="bg-surface rounded-md max-w-3xl w-full p-8 border border-line my-8">
            <div className="no-print flex justify-between items-center pb-4 mb-6 border-b border-line">
              <div className="text-sm font-semibold text-fg-2">
                Tiskový náhled dokumentu / zápisu ze schůze
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => window.print()}
                  className="btn btn-primary inline-flex"
                >
                  <Printer className="w-4 h-4" /> Vytisknout / Uložit jako PDF
                </button>
                <button
                  type="button"
                  onClick={() => setPrintDoc(null)}
                  className="btn"
                >
                  Zavřít
                </button>
              </div>
            </div>

            <div className="space-y-6 text-fg text-sm">
              <div className="border-b-2 border-fg pb-4 flex justify-between items-start gap-4">
                <div>
                  <div className="text-xs font-semibold text-fg-3">
                    {svj?.name || 'Společenství vlastníků jednotek'}
                  </div>
                  <div className="text-xs text-fg-3">
                    Sídlo: {svj?.address || ''} • IČO: {svj?.ico || ''}
                  </div>
                  <h2 className="text-xl font-semibold text-fg mt-2">{printDoc.title}</h2>
                </div>
                <div className="text-right text-xs shrink-0">
                  <div>Datum: <strong>{printDoc.doc_date}</strong></div>
                  {printDoc.doc_number && <div>Č. dok.: <strong>{printDoc.doc_number}</strong></div>}
                  {printDoc.meeting_location && <div>Místo: <strong>{printDoc.meeting_location}</strong></div>}
                </div>
              </div>

              {printDoc.meeting_attendees && (
                <div>
                  <h4 className="text-xs font-semibold text-fg-3 mb-1">
                    Přítomní vlastníci jednotek / Účastníci
                  </h4>
                  <div className="p-3 rounded-md bg-surface-2 border border-line text-xs whitespace-pre-line">
                    {printDoc.meeting_attendees}
                  </div>
                </div>
              )}

              {printDoc.meeting_agenda && (
                <div>
                  <h4 className="text-xs font-semibold text-fg-3 mb-1">
                    Program a průběh jednání / Obsah dokumentu
                  </h4>
                  <div className="p-3 rounded-md bg-surface border border-line text-xs whitespace-pre-line leading-relaxed">
                    {printDoc.meeting_agenda}
                  </div>
                </div>
              )}

              {printDoc.meeting_resolution && (
                <div>
                  <h4 className="text-xs font-semibold text-fg-3 mb-1">
                    Přijatá usnesení a závěry
                  </h4>
                  <div className="p-3 rounded-md bg-surface-2 border-2 border-line-strong text-xs font-semibold whitespace-pre-line leading-relaxed">
                    {printDoc.meeting_resolution}
                  </div>
                </div>
              )}

              <div className="grid grid-cols-2 gap-12 pt-12 text-xs text-fg-2">
                <div className="border-t border-line-strong pt-2 text-center">
                  Podpis zapisovatele / předsedy SVJ ({svj?.chairman_name || 'Statutární orgán'})
                </div>
                <div className="border-t border-line-strong pt-2 text-center">
                  Podpis ověřovatele zápisu / vlastníka jednotky
                </div>
              </div>
            </div>
          </div>
        </Overlay>
      )}
    </div>
  );
}
