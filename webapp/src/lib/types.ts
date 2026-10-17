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
