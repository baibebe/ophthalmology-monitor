export type Role = "admin" | "executive" | "user";

export interface Clinic {
  index: string;
  name: string;
  region: string;
  city: string;
  address: string;
  type: string;
  contacts: string;
  doctors: string;
  services: string;
  diagnostics: string;
  treatment: string;
  surgeries: string;
  nightLenses: string;
  brand: string;
  nightLensPrice: string;
  delivery: string;
  comment: string;
  /** Ссылка на Instagram клиники (проверенный http(s), иначе пусто). */
  instagram: string;
  /** Ссылка на карточку в 2GIS. */
  gis: string;
  /** «Да» / «Нет» / «» (нет данных) */
  lkz: string;
  cataract: string;
}

export interface Doctor {
  clinicIndex: string;
  clinic: string;
  city: string;
  address: string;
  name: string;
  specialty: string;
  experience: string;
  status: string;
  source: string;
}

/** Место работы врача: одна строка реестра «Врачи». */
export interface DoctorPlace {
  clinicIndex: string;
  clinic: string;
  city: string;
  address: string;
  specialty: string;
  experience: string;
  status: string;
  source: string;
}

/** Врач, объединённый по нормализованному ФИО со всеми клиниками. */
export interface DoctorProfile {
  /** Нормализованное ФИО — идентификатор в URL */
  id: string;
  /** Номер в списке: для подсчёта уникальных врачей без раскрытия имён */
  num: number;
  name: string;
  specialties: string[];
  experience: string;
  places: DoctorPlace[];
}

export interface PopulationRow {
  region: string;
  population: number;
  center: string;
  centerPopulation: number;
}

export interface Dataset {
  clinics: Clinic[];
  doctors: Doctor[];
  population: PopulationRow[];
}

export interface Session {
  login: string;
  role: Role;
}

export interface AuditEntry {
  ts: string;
  login: string;
  event: string;
  ip: string;
  details: string;
}
