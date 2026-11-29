// Typed wrappers around the Python methods in main.py.
import { callable } from "@decky/api";

export interface Pc {
  id: string;
  name: string;
  mac: string;
  /** The PC's network name (its Windows "Device name"), used to find it. */
  hostname: string | null;
  /** A fixed IP address or DNS name, for PCs that don't answer to their name. */
  address: string | null;
  /** The Tailscale device that wakes this PC from anywhere. */
  relay_id: string | null;
  relay_name: string | null;
}

export interface PcInput {
  /** Omit to add a new PC; set to update an existing one. */
  id?: string;
  name: string;
  mac: string;
  hostname: string;
  address: string;
  relay_id: string | null;
  relay_name: string | null;
}

export type PcState = "online" | "offline" | "waking" | "away" | "no_network" | "unknown";

export interface PcStatus {
  state: PcState;
  /**
   * Why the status is limited: nothing to check, its address can't be found,
   * or (away from home) Tailscale on the Deck is off or signed out.
   */
  reason?:
    | "no_address"
    | "unresolved"
    | "tailscale_missing"
    | "tailscale_off"
    | "tailscale_sign_in"
    | "diverted";
  /** Away from home: whether the Tailscale device that wakes the PC is online. */
  relay_online?: boolean;
  /** Away from home: that device isn't in the Tailscale account anymore. */
  relay_missing?: boolean;
  /** Another device answered at the PC's fixed IP address. */
  mac_mismatch?: boolean;
  /** While waking: seconds until Awaken stops waiting. */
  seconds_left?: number;
}

export type FormField =
  | "name"
  | "mac"
  | "hostname"
  | "address"
  | "relay"
  | "general";

export type SaveResult =
  | { ok: true; pc: Pc }
  | { ok: false; field: FormField; error: string };

export type WakeResult =
  | {
      ok: true;
      /** Awaken is waiting for the PC and will notify when it's on. */
      watching: boolean;
      /** The Deck is away from home and no Tailscale device is set up. */
      away?: boolean;
      /** Woken through this Tailscale device. */
      relay_name?: string;
      /** Tailscale on the Deck was off, so Awaken turned it on first. */
      tailscale_turned_on?: boolean;
    }
  | { ok: false; error: string; tailscale_turned_on?: boolean };

export type FindResult =
  | { ok: true; ip: string; mac: string; hostname: string | null }
  | { ok: false; field: FormField; error: string };

export interface FoundDevice {
  ip: string;
  mac: string;
  /** The name the router knows the device by. */
  name: string | null;
  /** The device answers to that name itself, so it can be found by name later. */
  answers_to_name: boolean;
  /** Already saved in Awaken. */
  saved: boolean;
}

export type SearchResult = { ok: true; devices: FoundDevice[] } | { ok: false; error: string };

export interface TailscaleDevice {
  id: string;
  name: string;
  os: string;
  online: boolean;
}

/** Tailscale on the Steam Deck. */
export interface TailscaleInfo {
  installed: boolean;
  connected: boolean;
  /** Signed out: connecting needs a sign-in in Desktop Mode. */
  needs_sign_in: boolean;
  /** The other devices in the tailnet (only while connected). */
  devices: TailscaleDevice[];
}

export type SwitchResult = { ok: true; connected: boolean } | { ok: false; error: string };

export const listPcs = callable<[], Pc[]>("list_pcs");
export const savePc = callable<[pc: PcInput], SaveResult>("save_pc");
export const removePc = callable<[pcId: string], boolean>("remove_pc");
export const wakePc = callable<[pcId: string], WakeResult>("wake_pc");
export const cancelWake = callable<[pcId: string], boolean>("cancel_wake");
export const getStatuses = callable<[], Record<string, PcStatus>>("get_statuses");
export const searchNetwork = callable<[], SearchResult>("search_network");
export const findDetails = callable<[hostname: string, address: string], FindResult>(
  "find_details",
);
export const getTailscale = callable<[], TailscaleInfo>("get_tailscale");
export const setTailscale = callable<[on: boolean], SwitchResult>("set_tailscale");

/** Emitted by the backend with (pcId, pcName, online) when a wake attempt finishes. */
export const WAKE_FINISHED_EVENT = "wake_finished";
export type WakeFinishedArgs = [pcId: string, pcName: string, online: boolean];

/**
 * Rejects with `message` if `promise` hasn't settled within `ms`. A backend
 * that failed to start never answers, so without this the UI would wait forever.
 */
export function withTimeout<T>(promise: Promise<T>, ms: number, message: string): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error(message)), ms);
    promise.then(
      (value) => {
        window.clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        window.clearTimeout(timer);
        reject(error);
      },
    );
  });
}

/** Turns an unexpected error from a backend call into a readable message. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
