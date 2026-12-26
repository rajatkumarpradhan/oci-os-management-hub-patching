terraform {
  required_version = ">= 1.9.0"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = ">= 6.0.0"
    }
  }
}

provider "oci" {
  tenancy_ocid = var.tenancy_ocid
  region       = var.region
}

variable "tenancy_ocid" {
  description = "Tenancy OCID. Only needed for a real plan or apply."
  type        = string

  validation {
    condition     = startswith(var.tenancy_ocid, "ocid1.tenancy.")
    error_message = "the tenancy OCID must start with ocid1.tenancy."
  }
}

variable "region" {
  description = "Region identifier, for example ap-mumbai-1."
  type        = string
}

variable "compartment_id" {
  description = "Compartment for the lifecycle environment and the group."
  type        = string

  validation {
    condition     = startswith(var.compartment_id, "ocid1.")
    error_message = "the compartment id must look like an OCID."
  }
}

variable "arch_type" {
  description = "Instance architecture."
  type        = string
  default     = "X86_64"

  validation {
    condition     = contains(["X86_64", "AARCH64"], var.arch_type)
    error_message = "the architecture is X86_64 or AARCH64."
  }
}

variable "os_family" {
  description = "Operating system family."
  type        = string
  default     = "ORACLE_LINUX_9"

  validation {
    condition     = contains(["ORACLE_LINUX_8", "ORACLE_LINUX_9"], var.os_family)
    error_message = "the OS family is ORACLE_LINUX_8 or ORACLE_LINUX_9."
  }
}

variable "vendor_name" {
  description = "Vendor of the operating system."
  type        = string
  default     = "ORACLE"

  validation {
    condition     = var.vendor_name == "ORACLE"
    error_message = "only the Oracle vendor source is wired up here."
  }
}

variable "vendor_software_source_id" {
  description = "OCID of the vendor software source the environment promotes from."
  type        = string

  validation {
    condition     = startswith(var.vendor_software_source_id, "ocid1.")
    error_message = "the software source id must look like an OCID."
  }
}

variable "stages" {
  description = "Lifecycle stages in promotion order: rank and name."
  type = list(object({
    rank = number
    name = string
  }))
  default = [
    { rank = 1, name = "canary" },
    { rank = 2, name = "wave-1" },
    { rank = 3, name = "wave-2" },
  ]

  validation {
    condition     = length(var.stages) > 0 && length(var.stages) <= 5
    error_message = "give between one and five stages."
  }

  validation {
    condition     = length(distinct([for stage in var.stages : stage.rank])) == length(var.stages)
    error_message = "stage ranks must be unique, they are the promotion order."
  }

  validation {
    condition     = length(distinct([for stage in var.stages : stage.name])) == length(var.stages)
    error_message = "stage names must be unique."
  }

  validation {
    condition     = alltrue([for stage in var.stages : stage.rank > 0])
    error_message = "stage ranks start at one."
  }
}

# The environment is the promotion path a patched package walks: a build lands
# in the first stage, then moves up only when that stage survives it.
resource "oci_os_management_hub_lifecycle_environment" "patching" {
  compartment_id = var.compartment_id
  display_name   = "patching-waves"
  description    = "Promotion path for OS patches, canary first."
  arch_type      = var.arch_type
  os_family      = var.os_family
  vendor_name    = var.vendor_name

  dynamic "stages" {
    for_each = var.stages
    content {
      rank         = stages.value.rank
      display_name = stages.value.name
    }
  }

  freeform_tags = {
    managed_by = "os-management-hub-patching"
  }
}

resource "oci_os_management_hub_managed_instance_group" "web" {
  compartment_id = var.compartment_id
  display_name   = "web-fleet"
  description    = "Instances patched through the lifecycle environment."
  arch_type      = var.arch_type
  os_family      = var.os_family
  vendor_name    = var.vendor_name

  software_source_ids = [var.vendor_software_source_id]

  freeform_tags = {
    managed_by = "os-management-hub-patching"
  }
}

output "lifecycle_environment_id" {
  description = "OCID of the lifecycle environment."
  value       = oci_os_management_hub_lifecycle_environment.patching.id
}

output "stage_names" {
  description = "Stage names in promotion order."
  value       = [for stage in var.stages : stage.name]
}

output "stage_count" {
  description = "How many stages the environment has."
  value       = length(var.stages)
}

output "instance_group_id" {
  description = "OCID of the managed instance group."
  value       = oci_os_management_hub_managed_instance_group.web.id
}
