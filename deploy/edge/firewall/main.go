package main

import (
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"net"
	"os"
	"os/exec"
	"strings"
)

type networkSettings struct {
	Address         string   `json:"address"`
	CIDRs           []string `json:"cidrs"`
	DiscoverySubnet string   `json:"discovery_subnet"`
}

type firewallContainer struct {
	Service   string   `json:"service"`
	Addresses []string `json:"addresses"`
}

func readJSON[T any](path string) (T, error) {
	var value T
	data, err := os.ReadFile(path)
	if err != nil {
		return value, err
	}
	if err := json.Unmarshal(data, &value); err != nil {
		return value, err
	}
	return value, nil
}

func validIPv4(value string) (string, error) {
	ip := net.ParseIP(value)
	if ip == nil || ip.To4() == nil {
		return "", fmt.Errorf("expected an IPv4 address, got %q", value)
	}
	return ip.To4().String(), nil
}

func validIPv4CIDR(value string) (string, bool, error) {
	ip, network, err := net.ParseCIDR(value)
	if err != nil {
		return "", false, err
	}
	if ip.To4() == nil {
		return "", false, nil
	}
	return network.String(), true, nil
}

// firewallPlan preserves the established project policy and command order.
func firewallPlan(settings networkSettings, containers []firewallContainer) ([][]string, error) {
	address, err := validIPv4(settings.Address)
	if err != nil {
		return nil, err
	}
	discovery, ipv4, err := validIPv4CIDR(settings.DiscoverySubnet)
	if err != nil {
		return nil, fmt.Errorf("invalid discovery subnet: %w", err)
	}
	if !ipv4 {
		return nil, errors.New("discovery subnet must be IPv4")
	}

	var ipv4CIDRs []string
	for _, cidr := range settings.CIDRs {
		parsed, isIPv4, err := validIPv4CIDR(cidr)
		if err != nil {
			return nil, fmt.Errorf("invalid source CIDR %q: %w", cidr, err)
		}
		if isIPv4 {
			ipv4CIDRs = append(ipv4CIDRs, parsed)
		}
	}

	var plan [][]string
	add := func(args ...string) { plan = append(plan, args) }
	add("-N", "MILK_INGRESS")
	add("-F", "MILK_INGRESS")
	add("-A", "MILK_INGRESS", "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "RETURN")
	add("-A", "MILK_INGRESS", "-s", discovery, "-j", "RETURN")
	for _, container := range containers {
		for _, rawAddress := range container.Addresses {
			ip, err := validIPv4(rawAddress)
			if err != nil {
				return nil, fmt.Errorf("invalid %s container address: %w", container.Service, err)
			}
			switch container.Service {
			case "nginx":
				add("-A", "MILK_INGRESS", "-d", ip, "-p", "tcp", "--dport", "8080", "-j", "RETURN")
			case "minio":
				for _, cidr := range ipv4CIDRs {
					add("-A", "MILK_INGRESS", "-s", cidr, "-d", ip, "-p", "tcp", "--dport", "9000", "-j", "RETURN")
				}
				add("-A", "MILK_INGRESS", "-d", ip, "-p", "tcp", "--dport", "9000", "-j", "DROP")
			}
		}
	}
	add("-A", "MILK_INGRESS", "-d", discovery, "-j", "DROP")
	add("-A", "MILK_INGRESS", "-j", "RETURN")

	add("--ensure-jump", "-C", "DOCKER-USER", "-j", "MILK_INGRESS", "--then", "-I", "DOCKER-USER", "1", "-j", "MILK_INGRESS")

	add("-N", "MILK_HOST")
	add("-F", "MILK_HOST")
	for _, cidr := range ipv4CIDRs {
		add("-A", "MILK_HOST", "-s", cidr, "-j", "RETURN")
	}
	add("-A", "MILK_HOST", "-j", "DROP")
	add("--remove-input-jumps", "INPUT", "MILK_HOST")
	add("--ensure-jump", "-C", "INPUT", "-d", address, "-p", "tcp", "--dport", "9000", "-j", "MILK_HOST", "--then", "-I", "INPUT", "1", "-d", address, "-p", "tcp", "--dport", "9000", "-j", "MILK_HOST")
	return plan, nil
}

func runIPTables(args ...string) ([]byte, error) {
	cmd := exec.Command("iptables", args...)
	output, err := cmd.CombinedOutput()
	if err != nil {
		return output, fmt.Errorf("iptables %s: %w: %s", strings.Join(args, " "), err, strings.TrimSpace(string(output)))
	}
	return output, nil
}

func applyPlan(plan [][]string) error {
	if _, err := runIPTables("-S", "DOCKER-USER"); err != nil {
		return errors.New("Docker DOCKER-USER chain unavailable; configure the supported iptables backend")
	}
	for _, args := range plan {
		if len(args) == 0 {
			continue
		}
		switch args[0] {
		case "--ensure-jump":
			separator := -1
			for i, arg := range args {
				if arg == "--then" {
					separator = i
					break
				}
			}
			if separator < 2 || separator == len(args)-1 {
				return errors.New("invalid ensure-jump operation")
			}
			if _, err := runIPTables(args[1:separator]...); err != nil {
				if _, insertErr := runIPTables(args[separator+1:]...); insertErr != nil {
					return insertErr
				}
			}
		case "--remove-input-jumps":
			if err := removeInputJumps(args[2]); err != nil {
				return err
			}
		default:
			if args[0] == "-N" {
				// Creating an existing chain is intentionally idempotent.
				_, _ = runIPTables(args...)
				continue
			}
			if _, err := runIPTables(args...); err != nil {
				return err
			}
		}
	}
	return nil
}

func removeInputJumps(chain string) error {
	output, err := runIPTables("-S", "INPUT")
	if err != nil {
		return err
	}
	for _, line := range strings.Split(string(output), "\n") {
		fields := strings.Fields(line)
		if len(fields) < 4 || fields[0] != "-A" || fields[1] != "INPUT" {
			continue
		}
		for i := 2; i+1 < len(fields); i++ {
			if fields[i] == "-j" && fields[i+1] == chain {
				if _, err := runIPTables(append([]string{"-D", "INPUT"}, fields[2:]...)...); err != nil {
					return err
				}
				break
			}
		}
	}
	return nil
}

func main() {
	networkPath := flag.String("network", "/run/network.json", "path to generated network settings")
	containersPath := flag.String("containers", "/run/firewall-containers.json", "path to safe container address inventory")
	flag.Parse()

	settings, err := readJSON[networkSettings](*networkPath)
	if err != nil {
		fatal(err)
	}
	containers, err := readJSON[[]firewallContainer](*containersPath)
	if err != nil {
		fatal(err)
	}
	plan, err := firewallPlan(settings, containers)
	if err != nil {
		fatal(err)
	}
	if err := applyPlan(plan); err != nil {
		fatal(err)
	}
	fmt.Println("Project ingress firewall installed; SSH and unrelated services preserved.")
}

func fatal(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}
