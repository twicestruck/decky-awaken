// Typed wrappers around the Python methods in main.py.
import { callable } from "@decky/api";

export interface Pc {
  id: string;
  name: string;
  mac: string;
  /** IPv4 address or hostname, used only to check whether the PC is on. */
  address: string | null;
}

export interface PcInput {
  /** Omit to add a new PC; set to update an existing one. */
  id?: string;
  name: string;
  mac: string;
  address: string;
}

export type PcState = "online" | "offline" | "waking" | "unknown";

export interface PcStatus {
  state: PcState;
  /** Why the status is limited: no address saved, or its hostname can't be found. */
  reason?: "no_address" | "unresolved";
  /** MAC address of the device answering at the PC's address, when on the same network. */
  seen_mac?: string | null;
  /** True when that device's MAC address differs from the saved one. */
  mac_mismatch?: boolean;
}

export type FormField = "name" | "mac" | "address" | "general";

export type SaveResult =
  | { ok: true; pc: Pc }
  | { ok: false; field: FormField; error: string };

export type WakeResult = { ok: true; watching: boolean } | { ok: false; error: string };

export type DetectResult = { ok: true; mac: string } | { ok: false; error: string };

export const listPcs = callable<[], Pc[]>("list_pcs");
export const savePc = callable<[pc: PcInput], SaveResult>("save_pc");
export const removePc = callable<[pcId: string], boolean>("remove_pc");
export const wakePc = callable<[pcId: string], WakeResult>("wake_pc");
export const getStatuses = callable<[], Record<string, PcStatus>>("get_statuses");
export const detectMac = callable<[address: string], DetectResult>("detect_mac");

/** Emitted by the backend with (pcId, pcName, online) when a wake attempt finishes. */
export const WAKE_FINISHED_EVENT = "wake_finished";
export type WakeFinishedArgs = [pcId: string, pcName: string, online: boolean];

/** Turns an unexpected error from a backend call into a readable message. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
