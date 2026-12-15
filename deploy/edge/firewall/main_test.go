package main

import (
	"reflect"
	"testing"
)

func TestFirewallPlanAllowsOnlyProjectSourcesForS3(t *testing.T) {
	settings := networkSettings{
		Address:         "192.168.0.114",
		CIDRs:           []string{"192.168.0.0/24", "172.23.0.1/32", "2001:db8::/64"},
		DiscoverySubnet: "172.28.243.0/24",
	}
	containers := []firewallContainer{
		{Service: "nginx", Addresses: []string{"172.28.243.2"}},
		{Service: "minio", Addresses: []string{"172.28.243.132", "172.26.0.2"}},
	}
	plan, err := firewallPlan(settings, containers)
	if err != nil {
		t.Fatal(err)
	}

	want := [][]string{
		{"-N", "MILK_INGRESS"},
		{"-F", "MILK_INGRESS"},
		{"-A", "MILK_INGRESS", "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-s", "172.28.243.0/24", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-d", "172.28.243.2", "-p", "tcp", "--dport", "8080", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-s", "192.168.0.0/24", "-d", "172.28.243.132", "-p", "tcp", "--dport", "9000", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-s", "172.23.0.1/32", "-d", "172.28.243.132", "-p", "tcp", "--dport", "9000", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-d", "172.28.243.132", "-p", "tcp", "--dport", "9000", "-j", "DROP"},
		{"-A", "MILK_INGRESS", "-s", "192.168.0.0/24", "-d", "172.26.0.2", "-p", "tcp", "--dport", "9000", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-s", "172.23.0.1/32", "-d", "172.26.0.2", "-p", "tcp", "--dport", "9000", "-j", "RETURN"},
		{"-A", "MILK_INGRESS", "-d", "172.26.0.2", "-p", "tcp", "--dport", "9000", "-j", "DROP"},
		{"-A", "MILK_INGRESS", "-d", "172.28.243.0/24", "-j", "DROP"},
		{"-A", "MILK_INGRESS", "-j", "RETURN"},
		{"--ensure-jump", "-C", "DOCKER-USER", "-j", "MILK_INGRESS", "--then", "-I", "DOCKER-USER", "1", "-j", "MILK_INGRESS"},
		{"-N", "MILK_HOST"},
		{"-F", "MILK_HOST"},
		{"-A", "MILK_HOST", "-s", "192.168.0.0/24", "-j", "RETURN"},
		{"-A", "MILK_HOST", "-s", "172.23.0.1/32", "-j", "RETURN"},
		{"-A", "MILK_HOST", "-j", "DROP"},
		{"--remove-input-jumps", "INPUT", "MILK_HOST"},
		{"--ensure-jump", "-C", "INPUT", "-d", "192.168.0.114", "-p", "tcp", "--dport", "9000", "-j", "MILK_HOST", "--then", "-I", "INPUT", "1", "-d", "192.168.0.114", "-p", "tcp", "--dport", "9000", "-j", "MILK_HOST"},
	}
	if !reflect.DeepEqual(plan, want) {
		t.Fatalf("unexpected firewall plan:\n got %#v\nwant %#v", plan, want)
	}
}

func TestFirewallPlanRejectsInvalidContainerAddress(t *testing.T) {
	_, err := firewallPlan(networkSettings{
		Address:         "192.168.0.114",
		CIDRs:           []string{"192.168.0.0/24"},
		DiscoverySubnet: "172.28.243.0/24",
	}, []firewallContainer{{Service: "minio", Addresses: []string{"invalid"}}})
	if err == nil {
		t.Fatal("expected invalid container address to be rejected")
	}
}
