/** Označení statutárního orgánu podle Nastavení: předseda společenství, nebo výbor. */
const committee = (svj) => svj?.statutory_body === 'committee';

/** Funkce pod podpisem: „předseda výboru“ / „předseda společenství“. */
export const chairRole = (svj) => (committee(svj) ? 'předseda výboru' : 'předseda společenství');
/** 7. pád: „Zastoupené předsedou výboru“. */
export const chairRoleBy = (svj) => (committee(svj) ? 'předsedou výboru' : 'předsedou společenství');
/** Kdo svolává a jedná: „výbor“ / „předseda“. */
export const bodyName = (svj) => (committee(svj) ? 'výbor' : 'předseda');
