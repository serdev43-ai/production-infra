# terraform test: no account, no token, nothing is created.
mock_provider "hcloud" {
  mock_resource "hcloud_primary_ip" {
    defaults = { id = "1", ip_address = "203.0.113.10" }
  }
  mock_resource "hcloud_server" {
    defaults = { id = "2", ipv6_address = "2001:db8::1" }
  }
  mock_resource "hcloud_firewall" {
    defaults = { id = "3" }
  }
  mock_resource "hcloud_ssh_key" {
    defaults = { id = "4" }
  }
}

variables {
  domain         = "example.com"
  ssh_public_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIDemoDemoDemoDemoDemoDemoDemoDemoDemoDemoDemo test"
}

run "only_expected_ports_are_open" {
  command = plan
  assert {
    condition     = toset([for rule in hcloud_firewall.main.rule : "${rule.protocol}/${coalesce(rule.port, "-")}"]) == toset(["tcp/22", "tcp/80", "tcp/443", "udp/443", "icmp/-"])
    error_message = "The firewall opens something unexpected."
  }
  assert {
    condition     = hcloud_server.main.delete_protection && hcloud_server.main.rebuild_protection && !hcloud_primary_ip.v4.auto_delete
    error_message = "The server with databases must be protected from deletion."
  }
}

run "every_subdomain_has_records" {
  command = plan
  assert {
    condition     = length(hcloud_zone_rrset.app) == 2 * length(var.subdomains) && contains(keys(hcloud_zone_rrset.app), "support/A")
    error_message = "Each subdomain needs an A and an AAAA record."
  }
}

run "dns_can_stay_elsewhere" {
  command = plan
  variables {
    manage_dns = false
  }
  assert {
    condition     = length(hcloud_zone.main) == 0 && length(hcloud_zone_rrset.app) == 0
    error_message = "No DNS must be created."
  }
}

run "ssh_can_be_closed" {
  command = plan
  variables {
    ssh_from = ["198.51.100.7/32"]
  }
  assert {
    condition     = one([for rule in hcloud_firewall.main.rule : rule.source_ips if rule.port == "22"]) == toset(["198.51.100.7/32"])
    error_message = "SSH must be open only for the given address."
  }
}

run "a_wrong_domain_is_rejected" {
  command = plan
  variables {
    domain = "https://Example.com"
  }
  expect_failures = [var.domain]
}

run "a_private_key_is_rejected" {
  command = plan
  variables {
    ssh_public_key = "-----BEGIN OPENSSH PRIVATE KEY-----"
  }
  expect_failures = [var.ssh_public_key]
}
