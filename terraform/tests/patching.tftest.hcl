# The provider is mocked, so the plan runs without credentials or a tenancy.
mock_provider "oci" {}

variables {
  tenancy_ocid              = "ocid1.tenancy.oc1..aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  region                    = "ap-mumbai-1"
  compartment_id            = "ocid1.compartment.oc1..aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  vendor_software_source_id = "ocid1.softwaresource.oc1.ap-mumbai-1.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
}

run "plans_three_stages_in_order" {
  command = plan

  assert {
    condition     = output.stage_count == 3
    error_message = "the default environment has three stages."
  }

  assert {
    condition     = length(output.stage_names) == 3 && output.stage_names[0] == "canary" && contains(output.stage_names, "wave-2")
    error_message = "the stages keep the order they were given."
  }

  assert {
    condition     = oci_os_management_hub_lifecycle_environment.patching.os_family == "ORACLE_LINUX_9"
    error_message = "the environment targets Oracle Linux 9 by default."
  }

  assert {
    condition     = oci_os_management_hub_managed_instance_group.web.arch_type == "X86_64"
    error_message = "the instance group matches the architecture."
  }
}

run "accepts_a_single_stage" {
  command = plan

  variables {
    stages = [{ rank = 1, name = "all" }]
  }

  assert {
    condition     = output.stage_count == 1
    error_message = "one stage is a valid, if blunt, promotion path."
  }
}

run "rejects_duplicate_ranks" {
  command = plan

  variables {
    stages = [
      { rank = 1, name = "canary" },
      { rank = 1, name = "wave-1" },
    ]
  }

  expect_failures = [var.stages]
}

run "rejects_duplicate_names" {
  command = plan

  variables {
    stages = [
      { rank = 1, name = "wave" },
      { rank = 2, name = "wave" },
    ]
  }

  expect_failures = [var.stages]
}

run "rejects_a_rank_of_zero" {
  command = plan

  variables {
    stages = [{ rank = 0, name = "canary" }]
  }

  expect_failures = [var.stages]
}

run "rejects_six_stages" {
  command = plan

  variables {
    stages = [for index in range(6) : { rank = index + 1, name = "wave-${index + 1}" }]
  }

  expect_failures = [var.stages]
}

run "rejects_an_unknown_architecture" {
  command = plan

  variables {
    arch_type = "SPARC"
  }

  expect_failures = [var.arch_type]
}

run "rejects_an_unsupported_os_family" {
  command = plan

  variables {
    os_family = "ORACLE_LINUX_7"
  }

  expect_failures = [var.os_family]
}

run "rejects_a_software_source_that_is_not_an_ocid" {
  command = plan

  variables {
    vendor_software_source_id = "latest"
  }

  expect_failures = [var.vendor_software_source_id]
}
