export type NoticeKind = "success" | "error" | "info";
export type Notify = (message: string, kind?: NoticeKind) => void;

export interface ConfirmationRequest {
  title: string;
  description: string;
  confirmLabel?: string;
  danger?: boolean;
  onConfirm: () => Promise<void>;
}

export type AskConfirmation = (request: ConfirmationRequest) => void;
