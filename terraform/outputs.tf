output "server_ip" {
  value = hcloud_primary_ip.v4.ip_address
}

output "dns" {
  description = "What to do with DNS."
  value = var.manage_dns ? {
    "name servers to set at the registrar" = hcloud_zone.main[0].authoritative_nameservers.assigned
    } : {
    "records to add by hand" = [for name in sort(tolist(var.subdomains)) : "${name}.${var.domain} A ${hcloud_primary_ip.v4.ip_address}"]
  }
}

output "ansible_inventory" {
  description = "terraform output -raw ansible_inventory > ../ansible/inventory.ini"
  value       = <<-INI
    [server]
    ${hcloud_primary_ip.v4.ip_address} ansible_user=root

    [server:vars]
    domain=${var.domain}
  INI
}
