terraform {
  required_version = ">= 1.10"

  required_providers {
    hcloud = {
      source  = "hetznercloud/hcloud"
      version = "~> 1.72"
    }
  }

  # The state contains no passwords, but it must not live on one laptop when a team works with it.
  # Hetzner Object Storage understands the S3 protocol: see backend.tf.example.
}

# The token is read from the variable HCLOUD_TOKEN and is never written to files.
provider "hcloud" {}
