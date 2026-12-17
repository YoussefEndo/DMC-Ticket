import { apiClientFetch, apiClientFetchBlob } from "@/lib/api/client";
import { buildQuery } from "@/lib/api/http";
import type {
  Attachment,
  AttachmentListResponse,
  AttachmentValidation,
  AttachmentValidationListResponse,
  Comment,
  CommentCreateInput,
  Ticket,
  TicketCreateInput,
  TicketDetail,
  TicketHistory,
  TicketListResponse,
  TicketStatusUpdateInput,
  TicketUpdateInput,
  UserSummary,
  ValidationDecisionInput,
} from "@/types/api";

export type TicketListFilters = {
  page?: number;
  page_size?: number;
  status?: string;
  search?: string;
  sort_by?: string;
  sort_order?: string;
  created_from?: string;
  created_to?: string;
  machine_id?: string;
  mold_id?: string;
  reference?: string;
  incident_from?: string;
  incident_to?: string;
};

export const ticketsApi = {
  list: (filters: TicketListFilters = {}) =>
    apiClientFetch<TicketListResponse>(`/tickets${buildQuery(filters)}`, { csrf: false }),

  get: (id: string) => apiClientFetch<TicketDetail>(`/tickets/${id}`, { csrf: false }),

  create: (payload: TicketCreateInput) =>
    apiClientFetch<Ticket>(`/tickets`, { method: "POST", body: payload }),

  update: (id: string, payload: TicketUpdateInput) =>
    apiClientFetch<Ticket>(`/tickets/${id}`, { method: "PATCH", body: payload }),

  cancel: (id: string) =>
    apiClientFetch<void>(`/tickets/${id}/cancel`, { method: "POST" }),

  changeStatus: (id: string, payload: TicketStatusUpdateInput) =>
    apiClientFetch<Ticket>(`/tickets/${id}/status`, { method: "PATCH", body: payload }),

  listComments: (id: string) =>
    apiClientFetch<Comment[]>(`/tickets/${id}/comments`, { csrf: false }),

  addComment: (id: string, payload: CommentCreateInput) =>
    apiClientFetch<Comment>(`/tickets/${id}/comments`, { method: "POST", body: payload }),

  listHistory: (id: string) =>
    apiClientFetch<TicketHistory[]>(`/tickets/${id}/history`, { csrf: false }),

  listAttachments: (id: string) =>
    apiClientFetch<AttachmentListResponse>(`/tickets/${id}/attachments`, { csrf: false }),

  uploadAttachment: (id: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiClientFetch<Attachment>(`/tickets/${id}/attachments`, {
      method: "POST",
      body: form,
    });
  },

  downloadAttachment: (ticketId: string, attachmentId: string) =>
    apiClientFetchBlob(`/tickets/${ticketId}/attachments/${attachmentId}/download`, { csrf: false }),

  deleteAttachment: (ticketId: string, attachmentId: string) =>
    apiClientFetch<void>(`/tickets/${ticketId}/attachments/${attachmentId}`, {
      method: "DELETE",
    }),

  listValidations: (ticketId: string) =>
    apiClientFetch<AttachmentValidationListResponse>(`/tickets/${ticketId}/validations`, {
      csrf: false,
    }),

  validateAttachment: (ticketId: string, attachmentId: string, payload: ValidationDecisionInput) =>
    apiClientFetch<AttachmentValidation>(
      `/tickets/${ticketId}/attachments/${attachmentId}/validate`,
      { method: "POST", body: payload },
    ),

  rejectAttachment: (ticketId: string, attachmentId: string, payload: { comment: string }) =>
    apiClientFetch<AttachmentValidation>(
      `/tickets/${ticketId}/attachments/${attachmentId}/reject`,
      { method: "POST", body: payload },
    ),
};

export const referencesApi = {
  listAssignableUsers: () => apiClientFetch<UserSummary[]>(`/users/assignable`, { csrf: false }),
};
