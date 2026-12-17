import type { AuthUser, Role } from "@/lib/auth-types";

export type TicketStatus = "NOUVEAU" | "EN_COURS" | "EN_ATTENTE_VALIDATION" | "CLOTURE";
export type ValidationStatus = "PENDING" | "APPROVED" | "REJECTED";
export type IncidentType =
  | "ERRONEOUS_DECLARATION"
  | "MISSING_DECLARATION"
  | "NEW_MOLD_VALIDATION"
  | "OTHER";

export type UserSummary = {
  id: string;
  username: string;
  full_name: string;
  role: Role;
};

export type AttachmentValidationSummary = {
  status: ValidationStatus;
  comment: string | null;
  validated_at: string | null;
};

export type Attachment = {
  id: string;
  ticket_id: string;
  file_name: string;
  mime_type: string;
  file_size: number;
  attachment_type: string;
  uploader: UserSummary;
  created_at: string;
  validation?: AttachmentValidationSummary | null;
};

export type AttachmentListResponse = {
  items: Attachment[];
  total: number;
};

export type AttachmentValidation = {
  id: string;
  ticket_id: string;
  attachment_id: string;
  status: ValidationStatus;
  comment: string | null;
  validated_at: string | null;
  validator: UserSummary;
  created_at: string;
};

export type AttachmentValidationListResponse = {
  items: AttachmentValidation[];
  total: number;
};

export type Comment = {
  id: string;
  ticket_id: string;
  content: string;
  is_internal: boolean;
  user: UserSummary;
  created_at: string;
};

export type TicketHistory = {
  id: string;
  ticket_id: string;
  action: string;
  old_value: string | null;
  new_value: string | null;
  user: UserSummary;
  created_at: string;
};

export type Ticket = {
  id: string;
  ticket_number: string;
  description: string;
  status: TicketStatus;
  requester: UserSummary;
  assignee: UserSummary | null;
  created_at: string;
  updated_at: string;

  incident_start_datetime: string | null;
  machine_id: string | null;
  mold_id: string | null;
  references_to_declare: string[] | null;
  error_message: string | null;
  incident_type: IncidentType | null;
};

export type TicketDetail = Ticket & {
  attachments: Attachment[];
  comments: Comment[];
};

export type TicketListResponse = {
  items: Ticket[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
};

// Six-field UAP1 DMC incident declaration submitted by the Demandeur.
export type TicketCreateInput = {
  incident_start_datetime: string;
  machine_id: string;
  mold_id: string;
  references_to_declare: string[];
  description: string;
  error_message?: string | null;
  incident_type?: IncidentType | null;
};

export type TicketUpdateInput = {
  incident_start_datetime?: string;
  machine_id?: string;
  mold_id?: string;
  references_to_declare?: string[];
  description?: string;
  error_message?: string | null;
  assigned_to?: string | null;
  incident_type?: IncidentType | null;
};

export type TicketStatusUpdateInput = {
  status: TicketStatus;
};

export type CommentCreateInput = {
  content: string;
  is_internal?: boolean;
};

export type ValidationDecisionInput = {
  comment?: string | null;
};

export type ApiErrorBody = {
  detail?: string | { msg?: string; loc?: unknown[] }[] | Record<string, unknown>;
};

export type { AuthUser };
