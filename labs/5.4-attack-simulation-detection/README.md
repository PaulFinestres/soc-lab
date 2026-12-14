# Lab 5.4 – Attack Simulation & Detection Validation

![OPNsense](https://custom-icon-badges.demolab.com/badge/OPNsense-EF7B4D?logo=opnsense&logoColor=white)
![Suricata](https://custom-icon-badges.demolab.com/badge/Suricata-EF3B2D?logo=suricata&logoColor=white)
![Wazuh](https://custom-icon-badges.demolab.com/badge/Wazuh-4A90E2?logo=wazuh&logoColor=white)
![Kali Linux](https://custom-icon-badges.demolab.com/badge/Kali_Linux-557C94?logo=kalilinux&logoColor=white)

**Status:** Completed

Lab 5.4 evaluates the detection pipeline established in the previous labs through controlled attack scenarios. It focuses on packet analysis, web enumeration, alert optimisation and SSH authentication attacks, with validation at both the network and endpoint levels. The final experiment extends detection to automated response using Wazuh.

## Table of Contents

- [Testing Environment](#testing-environment)
- [Packet Analysis and Custom Detection](#packet-analysis-and-custom-detection)
- [Web Application Enumeration](#web-application-enumeration)
- [SSH Authentication Attack](#ssh-authentication-attack)
- [Challenges and Troubleshooting](#challenges-and-troubleshooting)
- [Takeaways](#takeaways)

## Testing Environment

The tests reuse the infrastructure from [Lab 5.1](../5.1-network-architecture/README.md), the Suricata deployment from [Lab 5.2](../5.2-suricata-ids-ips/README.md) and the centralised monitoring configured in [Lab 5.3](../5.3-wazuh-siem/README.md).

| Component | Address | Role |
|---|---|---|
| Kali Linux (`soc-kali`) | `172.20.20.100` | Controlled test traffic |
| Windows Server | `10.0.50.10` | TCP NULL test target and internal DNS |
| Debian (`soc-dmz1`) | `10.0.40.10` | Nginx web server and SSH target |
| OPNsense | `172.20.80.14` (SOC interface) | Network inspection and prevention |
| Wazuh Manager | `172.20.80.10` | Event analysis and response coordination |

All attack simulations were performed against the lab infrastructure. Results were examined through packet captures, Suricata alerts, endpoint logs and Wazuh events.

## Packet Analysis and Custom Detection

Scapy was used to generate and inspect crafted TCP packets, examine their header fields and evaluate detection coverage through custom Suricata signatures.

### TCP NULL scan investigation

A custom signature was created to identify TCP packets with no flags set, targeting the internal server. The rule uses `flags:0` and stateless inspection.

Configuration and scripts:
- [Custom Suricata signature](rules/tcp-null.rules)
- [Scapy TCP NULL packet generator](scripts/null_scan.py)
- [Scapy packet listener](scripts/scapy_null_listener.py)

The scripts provide a minimal reproduction of the test. On Kali, start the listener in one terminal and run the generator in another. Both require Scapy and elevated privileges.

```bash
sudo python3 scripts/scapy_null_listener.py
# In a separate terminal:
sudo python3 scripts/null_scan.py
```

Ten crafted TCP packets were generated from Kali using Scapy. A local packet capture confirmed that all ten packets had no TCP flags set, matching the condition defined in the custom signature.

![TCP NULL packet generation and validation using Scapy](evidence/01-scapy-tcp-null-packet-validation.png)

During the test, the PF `normalize` counter on OPNsense increased from 64 to 74.

```bash
pfctl -si | grep -E 'normalize|state-mismatch'
```

![TCP NULL traffic and PF counters](evidence/02-tcp-null-scan-pf-counters.png)

The PF `normalize` counter increased by exactly ten, while the `state-mismatch` counter remained unchanged. This strongly indicates that the TCP NULL packets were rejected during firewall normalisation due to their invalid TCP flag configuration.

No matching Suricata alert for SID `100005` was observed, suggesting that firewall-level packet rejection may have limited detection visibility. The custom signature could therefore not be validated under these conditions.

## Web Application Enumeration

### IDS detection

DirBuster was used against the Nginx server in the DMZ over HTTP to enumerate directories and files. The aim was to observe reconnaissance activity before enabling prevention.

![DirBuster enumeration results](evidence/03-dirbuster-enumeration.png)

Suricata detected the activity on `LAN_DMZ` through the Emerging Threats signature `2008186` (ET SCAN DirBuster Web App Scan in Progress). The events were marked `allowed`, confirming detection without blocking for the matching traffic.

![DirBuster alerts on OPNsense](evidence/04-suricata-dirbuster-alerts.png)

### Alert thresholding and noise reduction

The initial scan generated many alerts within a short period. A subsequent test reached approximately 450 HTTP requests per second, illustrating the potential volume of reconnaissance traffic.

![DirBuster request rate](evidence/05-dirbuster-request-rate.png)

Two limits were added to `/usr/local/etc/suricata/threshold.config` to reduce repetitive alerts while retaining visibility of the scan.

| SID | Detection | Tracking | Limit |
|---|---|---|---|
| `2008186` | DirBuster web application scan | `by_dst` | 1 alert per 5 seconds |
| `2009885` | Unusually fast HTTP 404 responses | `by_dst` | 1 alert per 20 seconds |

Configuration: [threshold.config](configs/threshold.config)

![Suricata threshold configuration](evidence/06-suricata-threshold-configuration.png)

The `limit` threshold restricts alert generation per destination IP. For the HTTP response signature, the destination is the requesting client rather than the web server.

The following capture illustrates alert spacing during threshold testing. The results demonstrate qualitative noise reduction; an equivalent before-and-after event count was not measured.

![Suricata alerts during threshold testing](evidence/07-suricata-thresholded-alerts.png)

### Custom severity classification in Wazuh

Custom rules were added on the Wazuh Manager to extend the built-in Suricata parent rule `86601`. The rules map the original `alert.severity` field to local Wazuh alert levels, while preserving the original signature name in the description.

| Suricata severity | Wazuh rule ID | Wazuh level | Classification |
|---:|---:|---:|---|
| 1 | `100200` | 12 | HIGH |
| 2 | `100201` | 8 | MEDIUM |
| 3 | `100202` | 5 | LOW |

Configuration: [suricata_custom.xml](configs/suricata_custom.xml)

The final validation confirmed that severity classification remained functional after alert thresholding. DirBuster generated HIGH and MEDIUM alerts, while a controlled DNS lookup for a nonexistent domain generated a LOW alert.

![Final severity classification results in Wazuh](evidence/08-wazuh-suricata-severity-classification.png)

All three severity levels were successfully validated in Wazuh. Source and destination IP addresses, along with HTTP request details, were available for centralised investigation.

### IPS prevention

During the earlier web enumeration test, the action of SID `2011914` (ET SCAN DirBuster Scan in Progress) was changed to `drop` to validate inline prevention. This is a separate signature from SID `2008186`, used in the initial detection and thresholding tests.

OPNsense recorded blocked events from Kali towards the DMZ server on port `80`.

![Suricata blocking DirBuster traffic](evidence/09-suricata-dirbuster-blocked-events.png)

This confirms that Suricata enforced the selected IPS action against matching traffic.

## SSH Authentication Attack

### Authentication failure detection

An unauthorised ED25519 key was generated on Kali and used to attempt SSH authentication against `soc-dmz1` on TCP port `3333`.

The initial SSH logs did not explicitly report public-key authentication failures. To improve detection visibility, the logging level in `/etc/ssh/sshd_config` on `soc-dmz1` was changed to:

```text
LogLevel VERBOSE
```

This exposed `Failed publickey` events, allowing Wazuh to detect rejected authentication attempts.

### Event correlation

The built-in Wazuh rules provided both individual failure detection and correlation of repeated failures from the same source IP.

| Rule ID | Description | Level |
|---:|---|---:|
| `5716` | sshd: authentication failed. | 5 |
| `5720` | sshd: Multiple authentication failures. | 10 |

![SSH authentication failure correlation](evidence/10-wazuh-ssh-failure-correlation.png)

No corresponding Suricata alert was observed during the SSH authentication tests. Wazuh was able to identify the outcome through endpoint logs, illustrating the complementary visibility of the two detection layers.

### Automated response

Wazuh Active Response was configured in /var/ossec/etc/ossec.conf on the Manager to invoke the built-in firewall-drop executable on the endpoint reporting rule 5720, with a 60-second timeout.

Configuration excerpt: [active-response.xml](configs/active-response.xml)

For this controlled test, the frequency of rule `5720` was reduced from eight to three matching events using a local override. The original rule was retained apart from the frequency and `overwrite` attributes. To reproduce the change, copy the complete native rule into a custom rules file, retain its group context and change its opening tag as follows:

```xml
<rule id="5720" level="10" frequency="3" overwrite="yes">
```

For testing purposes the threshold was lowered and is based on logged authentication failures rather than individual SSH connections. 

The built-in response requires `iptables` on the Linux endpoint. The policy applies to any reporting endpoint that triggers rule `5720`, so trusted administration sources should be in the allowlist before enabling it.

Once the correlation threshold was reached, rule 651 recorded the execution of the firewall response.

![Wazuh correlation and Active Response alerts](evidence/11-wazuh-active-response-alerts.png)

The local firewall on `soc-dmz1` was then inspected to verify the creation of DROP rules in the `INPUT` and `FORWARD` chains for `172.20.20.100`.

![Dynamic endpoint firewall rules](evidence/12-endpoint-firewall-drop-rules.png)

Further SSH attempts from Kali timed out rather than returning an authentication failure, confirming that the automated firewall response successfully blocked SSH connectivity to the endpoint.

![SSH connection timeout after automated blocking](evidence/13-kali-ssh-blocking-validation.png)

## Challenges and Troubleshooting

### TCP NULL packet detection

The custom Suricata signature did not generate an alert during the TCP NULL test.

Inspection of the OPNsense PF counters revealed an increase in packet normalisation drops, suggesting that firewall processing affected the visibility of the crafted packets.

### SSH authentication logging

Initial OpenSSH logs did not explicitly report public-key authentication failures.

Increasing the logging level to `VERBOSE` in `/etc/ssh/sshd_config` exposed the authentication failures required for Wazuh detection and correlation.

### Active Response dependency

The initial firewall response could not enforce blocking because `iptables` was missing from the Debian endpoint.

Installing the package resolved the issue, allowing Wazuh to dynamically create firewall rules and block subsequent SSH connections from Kali.

## Takeaways

This lab demonstrated the value of combining network inspection with endpoint event analysis. Suricata detected web reconnaissance and blocked matching traffic, while Wazuh provided centralised classification, SSH authentication correlation and an automated response based on endpoint events.

The experiments also highlighted the importance of validating detection coverage, managing event volume and checking that a response is actually enforced. These results complete the practical evaluation of the detection pipeline established across the SOC lab.

## Next Step

With network and endpoint detection validated, the next step is to investigate suspicious network activity through packet-level analysis.

**Lab 5.5 – Network Forensics with Wireshark** will focus on analysing captured network traffic, reconstructing a simulated security incident and correlating packet-level observations with Suricata alerts and Wazuh events.
