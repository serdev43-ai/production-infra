variable "domain" {
  description = "Domain that belongs to you. Applications live on its subdomains."
  type        = string
  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]*[a-z0-9])?\\.)+[a-z]{2,}$", var.domain))
    error_message = "Write the domain without https:// and in lower case, for example example.com."
  }
}

variable "ssh_public_key" {
  description = "Your public SSH key: the text that begins with ssh-ed25519."
  type        = string
  validation {
    condition     = can(regex("^(ssh-ed25519|ecdsa-sha2-nistp256|sk-ssh-ed25519@openssh.com) ", var.ssh_public_key))
    error_message = "This must be a public key of a modern type, for example from ~/.ssh/id_ed25519.pub."
  }
}

variable "ssh_from" {
  description = "Addresses that may use SSH. GitHub Actions has no fixed addresses, so the default is everybody; only keys are accepted anyway."
  type        = list(string)
  default     = ["0.0.0.0/0", "::/0"]
}

variable "server_type" {
  description = "Plan of the server. The applications together need 8 GB of memory. ARM plans (CAX) need images built for ARM."
  type        = string
  default     = "cx33"
}

variable "location" {
  description = "Data centre: nbg1 and fsn1 are in Germany, hel1 is in Finland."
  type        = string
  default     = "nbg1"
}

variable "subdomains" {
  description = "Subdomains that lead to the server."
  type        = set(string)
  default     = ["leads", "invoices", "jobs", "pipeline", "support", "grafana"]
}

variable "manage_dns" {
  description = "Create the DNS zone in Hetzner. Turn off if DNS of the domain is managed elsewhere, then add the records from the output by hand."
  type        = bool
  default     = true
}

variable "server_backups" {
  description = "Daily copies of the whole disk by Hetzner, for about 20% of the server price. Databases have their own verified backups without it."
  type        = bool
  default     = false
}
