locals {
  name   = "automation"
  labels = { project = "production-infra", managed-by = "terraform" }
  records = var.manage_dns ? merge([
    for name in var.subdomains : {
      "${name}/A"    = { name = name, type = "A", value = hcloud_primary_ip.v4.ip_address }
      "${name}/AAAA" = { name = name, type = "AAAA", value = hcloud_server.main.ipv6_address }
    }
  ]...) : {}
}

resource "hcloud_ssh_key" "admin" {
  name       = "${local.name}-admin"
  public_key = var.ssh_public_key
  labels     = local.labels
}

# A separate address survives the replacement of the server, so DNS does not change.
resource "hcloud_primary_ip" "v4" {
  name        = "${local.name}-v4"
  type        = "ipv4"
  location    = var.location
  auto_delete = false
  labels      = local.labels
}

resource "hcloud_firewall" "main" {
  name   = local.name
  labels = local.labels

  rule {
    description = "SSH, keys only"
    direction   = "in"
    protocol    = "tcp"
    port        = "22"
    source_ips  = var.ssh_from
  }

  dynamic "rule" {
    for_each = { "HTTP, redirects to HTTPS" = ["tcp", "80"], "HTTPS" = ["tcp", "443"], "HTTP/3" = ["udp", "443"] }
    content {
      description = rule.key
      direction   = "in"
      protocol    = rule.value[0]
      port        = rule.value[1]
      source_ips  = ["0.0.0.0/0", "::/0"]
    }
  }

  rule {
    description = "Ping"
    direction   = "in"
    protocol    = "icmp"
    source_ips  = ["0.0.0.0/0", "::/0"]
  }
}

resource "hcloud_server" "main" {
  name         = local.name
  server_type  = var.server_type
  image        = "ubuntu-24.04"
  location     = var.location
  ssh_keys     = [hcloud_ssh_key.admin.id]
  firewall_ids = [hcloud_firewall.main.id]
  backups      = var.server_backups
  labels       = local.labels

  public_net {
    ipv4 = hcloud_primary_ip.v4.id
  }

  # The databases live here. Remove both lines consciously, when the server is really not needed.
  delete_protection  = true
  rebuild_protection = true

  lifecycle {
    prevent_destroy = true
    # A new key or a newer image must not replace a working server.
    ignore_changes = [ssh_keys, image]
  }
}

resource "hcloud_zone" "main" {
  count             = var.manage_dns ? 1 : 0
  name              = var.domain
  mode              = "primary"
  ttl               = 300
  delete_protection = true
  labels            = local.labels
}

resource "hcloud_zone_rrset" "app" {
  for_each = local.records
  zone     = hcloud_zone.main[0].name
  name     = each.value.name
  type     = each.value.type
  records  = [{ value = each.value.value }]
}

# Only Let's Encrypt and ZeroSSL (the reserve of Caddy) may issue certificates for the domain.
resource "hcloud_zone_rrset" "caa" {
  count   = var.manage_dns ? 1 : 0
  zone    = hcloud_zone.main[0].name
  name    = "@"
  type    = "CAA"
  records = [{ value = "0 issue \"letsencrypt.org\"" }, { value = "0 issue \"sectigo.com\"" }]
}
