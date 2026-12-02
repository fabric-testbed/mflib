# MIT License
#
# Copyright (c) 2023 FABRIC Testbed
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#


import json
import traceback
import os
from typing import Optional
import requests as _req

try:
    from fabrictestbed_extensions.fablib.fablib import FablibManager
except ImportError:
    FablibManager = None

from cryptography.hazmat.primitives import serialization as crypto_serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.backends import default_backend as crypto_default_backend
from os import chmod

import logging

from mflib.core import Core
from mflib import switch_ports


class MFLib(Core):
    """
    MFLib allows for adding and controlling the MeasurementFramework in a Fabric experiementers slice.
    """
    mflib_class_version = "1.0.43"
    __version__ = mflib_class_version
    __VERSION__ = mflib_class_version

    # @property
    # def FM(self):
    #     if self._FM is None:
    #         self._FM = FablibManager()
    #     return self._FM

    def set_mflib_logger(self):
        """
        Sets up the mflib logging file. The filename is created from the self.logging_filename.
        Note that the self.logging_filename will be set with the slice when the slice name is set.

        This method uses the logging filename inherited from Core.
        """

        self.mflib_logger = logging.getLogger(__name__)
        self.mflib_logger.propagate = False  # needed?
        self.mflib_logger.setLevel(self.log_level)

        formatter = logging.Formatter(
            "%(asctime)s %(name)-8s %(levelname)-8s %(message)s",
            datefmt="%m/%d/%Y %H:%M:%S %p",
        )

        # Make sure log directory exists
        if not os.path.exists(self.log_directory):
            os.makedirs(self.log_directory)

        # Remove existing log handler if present
        if self.mflib_log_handler:
            self.remove_mflib_log_handler(self.mflib_log_handler)

        file_handler = logging.FileHandler(self.log_filename)
        file_handler.setLevel(self.log_level)
        file_handler.setFormatter(formatter)

        # self.mflib_logger.addHandler(file_handler)
        self.add_mflib_log_handler(file_handler)

    def remove_mflib_log_handler(self, log_handler):
        """
        Removes the given log handler from the mflib_logger.

        Args:
            log_handler (logging handler): Log handler to remove from mflib_logger
        """
        if self.mflib_logger:
            self.mflib_logger.removeHandler(log_handler)

    def add_mflib_log_handler(self, log_handler):
        """
        Adds the given log handler to the mflib_logger. Note log handler needs to be created with set_mflib_logger first.

        Args:
            log_handler (logging handler): Log handler to add to the mflib_logger.
        """
        if self.mflib_logger:
            self.mflib_logger.addHandler(log_handler)

    # This is a temporary method needed untill modify slice ability is avaialble.
    @staticmethod
    def addMeasNode(
        slice,
        cores=4,
        ram=16,
        disk=500,
        site="EDC",
        image="default_ubuntu_24",
    ):
        """
        Adds Measurement node and measurement network to an unsubmitted slice object.

        Args:
            slice (fablib.slice): Slice object already set with experiment topology.
            cores (int, optional): Cores for measurement node. Defaults to 4 cores.
            ram (int, optional): _description_. Defaults to 16 GB ram.
            disk (int, optional): _description_. Defaults to 500 GB disk.
            network_type (string, optional): _description_. Defaults to FABNetv4.
            site (string, optional): _description_. Defaults to NCSA.
        """
        if FablibManager is None:
            raise ImportError(
                "FABlib is required for addMeasNode(). Install fabrictestbed-extensions to use slice mode."
            )

        interfaces = {}
        meas_nodename = "meas-node"
        meas_node = None
        meas_interface = None
        meas_net = None
        meas_site = site

        # Create L3 meas net at each site of the slice
        for node in slice.get_nodes():
            this_site = node.get_site()
            if slice.get_l3network(name=f"l3_meas_net_{this_site}") is None:
                slice.add_l3network(name=f"l3_meas_net_{this_site}", type="IPv4")

        # Create L3 meas net at meas node site of the slice
        meas_net = slice.get_l3network(name=f"l3_meas_net_{meas_site}")
        if meas_net is None:
            meas_net = slice.add_l3network(name=f"l3_meas_net_{meas_site}", type="IPv4")

        for node in slice.get_nodes():
            this_site = node.get_site()
            this_nodename = node.get_name()
            this_meas_net_interface = None
            this_meas_net = slice.get_l3network(name=f"l3_meas_net_{this_site}")
            # this_meas_net_interfaces = this_meas_net.get_interfaces()
            # if len(this_meas_net_interfaces) > 0:
            #     for interface in this_meas_net_interfaces:
            #         if node == interface.get_node():
            #             this_meas_net_interface = interface
            #             break

            this_meas_net_interface = this_meas_net.get_interface(
                name=(f"meas_nic_{this_nodename}_{this_site}")
            )
            if this_meas_net_interface is None:
                this_meas_net_interface = node.add_component(
                    model="NIC_Basic",
                    name=(f"meas_nic_{this_nodename}_{this_site}"),
                ).get_interfaces()[0]
                this_meas_net_interface.set_mode("auto")
                this_meas_net.add_interface(this_meas_net_interface)
            node.add_route(
                subnet=meas_net.get_subnet(), next_hop=this_meas_net.get_gateway()
            )

        try:
            meas_node = slice.get_node(name=meas_nodename)
        except Exception as e:
            if "Node not found" in str(e):
                meas_node = slice.add_node(name=meas_nodename, site=meas_site)
                meas_node.set_capacities(cores=cores, ram=ram, disk=disk)
                meas_node.set_image(image)
                meas_interface = meas_node.add_component(
                    model="NIC_Basic",
                    name=(f"meas_nic_{meas_nodename}_{meas_site}"),
                ).get_interfaces()[0]
                meas_interface.set_mode("auto")
                meas_net.add_interface(meas_interface)
            else:
                print(f"Exception: {e}")
                # traceback.print_exc()
        meas_node.add_route(
            subnet=FablibManager.FABNETV4_SUBNET, next_hop=meas_net.get_gateway()
        )

        if len(meas_net.get_interfaces()) == 0:
            meas_interface = meas_node.add_component(
                model="NIC_Basic",
                name=(f"meas_nic_{meas_nodename}_{meas_site}"),
            ).get_interfaces()[0]
            meas_interface.set_mode("auto")
            meas_net.add_interface(meas_interface)

        logging.info(
            f'Added Meas node & network to slice "{slice.get_name()}" topology. Cores: {cores}  RAM: {ram}GB Disk {disk}GB'
        )

    def __init__(
        self,
        slice="",
        local_storage_directory="/tmp/mflib",
        mf_repo_branch="latest",
        optimize_repos=False,
        node=None,
        slice_name: Optional[str] = None,
    ):
        """
        Constructor
        Args:
            slice (fablib.slice): Slice object already set with experiment topology.
            local_storage_directory (str, optional): Directory where local data will be stored. Defaults to "/tmp/mflib".
            mf_repo_branch (str, optional): MeasurementFramework git branch or tag to clone onto the meas node. Defaults to "latest": the release GitHub labels Latest, looked up when the repo is cloned (falls back to "main" if the lookup fails). Pass e.g. "main" or "v1.0.6" to use a specific branch or tag.
            node: Optional node-like object exposing execute/upload/download methods.
            slice_name (str, optional): Local storage name when running without a FABlib slice.
        """
        super().__init__(
            local_storage_directory=local_storage_directory,
            mf_repo_branch=mf_repo_branch,
        )
        # self._FM = None
        self.mflib_log_handler = None

        if slice and node:
            raise ValueError(
                "Provide either slice or node when constructing MFLib, not both."
            )

        if node is not None:
            self._meas_node = node
            resolved_slice_name = slice_name
            if resolved_slice_name is None and hasattr(node, "get_name"):
                resolved_slice_name = node.get_name()
            self.slice_name = resolved_slice_name or self.measurement_node_name

        if slice:
            self.slice = slice
            self.init(self.slice, optimize_repos)

    def init(self, slice, optimize_repos):
        """
        Sets up the slice to ensure it can be monitored. Sets up basic software on Measurement Node and experiment nodes.
        Slice must already have a Measurement Node.
        See log file for details of init output.

        Args:
            slice_name (str): The name of the slice to be monitored.
        Returns:
            Bool: False if no Measure Node found or a init process fails. True otherwise.

        """

        ########################
        # Get slice
        ########################
        slice_name = slice.get_name()

        #self.slice = fablib.get_slice(name=slice_name)
        #self.slice = self.FM.get_slice(name=slice_name)

        print(f'Inititializing slice "{slice_name}" for MeasurementFramework.')

        self.set_mflib_logger()

        if optimize_repos:
            msg = f'Optimizing Software Repositories fetch strategies for "{slice_name}"...'
            print(msg)
            self.mflib_logger.info(msg)
            self._optimize_repos()

        self.mflib_logger.info(
            f'Inititializing slice "{slice_name}" for MeasurementFramework.'
        )
        ########################
        # Check for prequisites
        #######################

        # Does Measurement Node exist in topology?
        if not self.meas_node:
            print("Failed to find meas node. Need to addMeasureNode first.")
            self.mflib_logger.warning(
                "Failed to find meas node. Need to addMeasureNode first."
            )
            return False

        print(
            f"Found meas node as {self.meas_node.get_name()} at {self.meas_node.get_management_ip()}"
        )
        self.mflib_logger.info(
            f"Found meas node as {self.meas_node.get_name()} at {self.meas_node.get_management_ip()}"
        )

        bss = self.get_bootstrap_status()
        if "msg" in bss:
            print(f"Bootstrap Download failed {bss['msg']}")
            return False
        if bss:
            # print("Bootstrap status is")
            # print(bss)
            self.mflib_logger.info("Bootstrap status is")
            self.mflib_logger.info(bss)
        else:
            print("Bootstrap status not found. Will now start bootstrap process...")
            self.mflib_logger.info(
                "Bootstrap status not found. Will now start bootstrap process..."
            )

        if "status" in bss and bss["status"] == "ready":
            # Slice already instrumentized and ready to go.
            self.get_mfuser_private_key()
            print("Bootstrap status indicates Slice Measurement Framework is ready.")
            self.mflib_logger.info(
                "Bootstrap status indicates Slice Measurement Framework is ready."
            )
            return
        else:
            ###############################
            # Need to do some bootstrapping
            ###############################

            ######################
            # Create MFUser keys
            #####################
            if "mfuser_keys" in bss and bss["mfuser_keys"] == "ok":
                print("mfuser_keys already generated")
                self.mflib_logger.info("mfuser_keys already generated")
            else:
                # if True:
                print("Generating MFUser Keys...")
                self.mflib_logger.info("Generating MFUser Keys...")
                key = rsa.generate_private_key(
                    backend=crypto_default_backend(),
                    public_exponent=65537,
                    key_size=2048,
                )

                private_key = key.private_bytes(
                    crypto_serialization.Encoding.PEM,
                    crypto_serialization.PrivateFormat.TraditionalOpenSSL,
                    crypto_serialization.NoEncryption(),
                )

                public_key = key.public_key().public_bytes(
                    crypto_serialization.Encoding.OpenSSH,
                    crypto_serialization.PublicFormat.OpenSSH,
                )

                # Decode to printable strings
                private_key_str = private_key.decode("utf-8")
                public_key_str = public_key.decode("utf-8")

                # Save public key & change mode
                public_key_file = open(self.local_mfuser_public_key_filename, "w")
                public_key_file.write(public_key_str)
                public_key_file.write("\n")
                public_key_file.close()
                chmod(self.local_mfuser_public_key_filename, 0o644)

                # Save private key & change mode
                private_key_file = open(self.local_mfuser_private_key_filename, "w")
                private_key_file.write(private_key_str)
                private_key_file.close()
                chmod(self.local_mfuser_private_key_filename, 0o600)

                # Upload mfuser keys to default user dir for future retrieval
                self._upload_mfuser_keys()

                self._update_bootstrap("mfuser_keys", "ok")
                print("MFUser key generation Done.")
                self.mflib_logger.info("MFUser key generation Done.")

            ###############################
            # Add mfusers
            ##############################
            if "mfuser_accounts" in bss and bss["mfuser_accounts"] == "ok":
                print("mfuser accounts are already setup.")
                self.mflib_logger.info("mfuser already setup.")
            else:
                # if True:
                # Install mflib user/environment
                msg = f"Installing mfuser account..."
                self.mflib_logger.info(msg)
                print(msg)
                mfusers_install_success = True

                # Upload keys
                # Ansible.pub is nolonger a good name here
                threads = []
                for node in self.slice.get_nodes():
                    try:
                        threads.append(
                            node.upload_file(
                                self.local_mfuser_public_key_filename, "mfuser.pub"
                            )
                        )

                    except Exception as e:
                        print(f"Failed to upload keys: {e}")
                        self.mflib_logger.exception("Failed to upload keys.")

                        mfusers_install_success = False

                # Add user
                threads = []

                for node in self.slice.get_nodes():
                    try:
                        cmd = (
                            f"sudo useradd -s /bin/bash -G root -m mfuser;"
                            f"sudo mkdir /home/mfuser/.ssh;"
                            f"sudo chmod 700 /home/mfuser/.ssh;"
                            f"echo 'mfuser ALL=(ALL:ALL) NOPASSWD: ALL' | sudo tee -a /etc/sudoers.d/90-cloud-init-users;"
                            f"sudo mv mfuser.pub /home/mfuser/.ssh/mfuser.pub;"
                            f"sudo cat /home/mfuser/.ssh/mfuser.pub | sudo tee -a /home/mfuser/.ssh/authorized_keys;"
                            f"sudo chmod 644 /home/mfuser/.ssh/authorized_keys;"
                            f"sudo touch /home/mfuser/os_image_{node.get_image()};"
                            f"sudo chown -R mfuser:mfuser /home/mfuser/.ssh;"
                        )
                        threads.append(node.execute_thread(cmd))

                    except Exception as e:
                        print(f"Failed to setup mfuser: {e}")
                        self.mflib_logger.exception(f"Failed to setup mfuser user.")
                        mfusers_install_success = False

                for thread in threads:
                    stdout, stderr = thread.result()
                    if stdout:
                        self.core_logger.debug(f"STDOUT useradd mfuser: {stdout}")
                    if stderr:
                        self.core_logger.error(f"STDERR useradd mfuser: {stderr}")

                if not self._copy_mfuser_keys_to_mfuser_on_meas_node():
                    mfusers_install_success = False

                if mfusers_install_success:
                    self._update_bootstrap("mfuser_accounts", "ok")
                    msg = f"Installing mfuser account done."
                    print(msg)
                    self.mflib_logger.info(msg)
                else:
                    msg = f"Installing mfuser account failed."
                    print(msg)
                    self.mflib_logger.info(msg)
                    return False

            #######################
            # Clone mf repo
            #######################
            if "repo_cloned" in bss and bss["repo_cloned"] == "ok":
                msg = f"Measurement Framework github repository already cloned."
                print(msg)
                self.mflib_logger.info(msg)
            else:
                # if True:
                if self._clone_mf_repo():
                    self._update_bootstrap("repo_cloned", "ok")
                else:
                    msg = f"Measurement Framework github repository clone Failed."
                    return False

            #######################################
            # Create measurement network interfaces
            # & Get hosts info for hosts.ini
            ######################################
            if "meas_network" in bss and bss["meas_network"] == "ok":
                msg = f"Measurement Network already setup."
                print(msg)
                self.mflib_logger.info(msg)
            else:
                # if True:
                self._make_hosts_ini_file(set_ip=True)
                self._update_bootstrap("meas_network", "ok")

            #######################
            # Set the measurement node
            # in the hosts files
            #######################
            if "hosts_set" in bss and bss["hosts_set"] == "ok":
                msg = f"/etc/host entries already set."
                print(msg)
                self.mflib_logger.info(msg)
            else:
                self._set_all_hosts_file()
                self._update_bootstrap("hosts_set", "ok")

            #######################
            # Run Bootstrap script
            ######################
            if "bootstrap_script" in bss and bss["bootstrap_script"] == "ok":
                print("Bootstrap script already run on measurment node.")
            else:
                # if True:
                print("Bootstrapping measurement node via bash...")
                self.mflib_logger.info("Bootstrapping measurement node via bash...")
                self._run_bootstrap_script()
                self._update_bootstrap("bootstrap_script", "ok")

            if "bootstrap_ansible" in bss and bss["bootstrap_ansible"] == "ok":
                print("Bootstrap ansible script already run on measurement node.")
            else:
                # if True:
                print("Bootstrapping measurement node via ansible...")
                self.mflib_logger.info("Bootstrapping measurement node via ansible...")
                if self._run_bootstrap_ansible():
                    self._update_bootstrap("bootstrap_ansible", "ok")
                else:
                    return False

            self._update_bootstrap("status", "ready")
            print("Inititialization Done.")
            self.mflib_logger.info("Inititialization Done.")
            return True

    def instrumentize(self, services=["prometheus", "elk"]):
        """
        Instrumentize the slice. This is a convenience method that sets up & starts the monitoring of the slice. Sets up Prometheus, ELK & Grafana.

        Args:
            services(List of Strings): Just add the listed components. Options are elk or prometheus.

        Returns:
            dict   : The output from each phase of instrumetizing.
        """
        if not getattr(self, "slice", None):
            raise RuntimeError(
                "instrumentize() needs a FABlib slice: construct MFLib(slice). "
                "MFLib(node=...) supports only service calls (create, info, start, stop, ...)."
            )

        all_data = {}

        if not services:
            msg = f"Nothing to Instrumentize on FABRIC Slice {self.slice_name}"
            print(msg)
            self.mflib_logger.debug(msg)
            return all_data

        msg = f'Instrumentizing slice "{self.slice_name}"'
        print(msg)

        self.mflib_logger.debug(msg)

        for service in services:
            service = service.strip()
            if "prometheus" == service:
                msg = f"   Setting up Prometheus..."
                print(msg)
                self.mflib_logger.debug(msg)

                prom_data = self.create("prometheus")
                if not prom_data["success"]:
                    print(prom_data)
                self.mflib_logger.debug(prom_data)

                msg = f"   Setting up Prometheus done."
                print(msg)
                self.mflib_logger.debug(msg)

                all_data["prometheues"] = prom_data # deprected typo
                all_data["prometheus"] = prom_data

                # Install the default grafana dashboards.
                msg = f"   Setting up grafana_manager & dashboards..."
                print(msg)
                self.mflib_logger.info(msg)

                grafana_manager_data = self.create("grafana_manager")
                if not grafana_manager_data["success"]:
                    print(grafana_manager_data)
                self.mflib_logger.debug(grafana_manager_data)

                msg = f"   Setting up grafana_manager & dashboards done."
                print(msg)
                self.mflib_logger.info(msg)
                all_data["grafana_manager"] = grafana_manager_data

                # Dashboard linking each interface to its data-switch port on public-metrics.
                # Not fatal: the slice is still monitored without it.
                try:
                    all_data["switch_ports"] = self.add_switch_port_dashboard()
                except Exception as e:
                    msg = f"   Switch port dashboard failed: {e}"
                    print(msg)
                    self.mflib_logger.exception(msg)

                # Web page served by Prometheus' nginx at /mf/ (see web_ui_url).
                # Not fatal either: everything it does is also available here.
                msg = f"   Setting up web_ui..."
                print(msg)
                self.mflib_logger.info(msg)
                web_ui_data = self.create("web_ui")
                if not web_ui_data.get("success"):
                    # {} when the cloned MeasurementFramework predates web_ui.
                    print(f"   web_ui not set up: {web_ui_data or 'this MeasurementFramework version has no web_ui service'}")
                self.mflib_logger.debug(web_ui_data)
                all_data["web_ui"] = web_ui_data
                msg = f"   Setting up web_ui done."
                print(msg)
                self.mflib_logger.info(msg)

            elif service == "route_flow":
                # route_flow needs the experiment topology, which only the client
                # (with the slice object) can collect; pass it as the service data.
                from mflib import route_flow
                msg = f"   Setting up route_flow..."
                print(msg)
                self.mflib_logger.debug(msg)
                topology = route_flow.collect_experiment_topology(
                    self.slice, meas_node_name=self.measurement_node_name
                )
                service_data = self.create("route_flow", data={"experiment_topology": topology})
                if not service_data["success"]:
                    print(service_data)
                self.mflib_logger.debug(service_data)
                msg = f"   Setting up route_flow done."
                print(msg)
                self.mflib_logger.debug(msg)
                all_data[service] = service_data
            elif service:
                msg = f"   Setting up {service}..."
                print(msg)
                self.mflib_logger.debug(msg)

                service_data = self.create(service)
                if not service_data["success"]:
                    print(service_data)
                self.mflib_logger.debug(service_data)

                msg = f"   Setting up {service} done."
                print(msg)
                self.mflib_logger.debug(msg)
                all_data[service] = service_data

        msg = f"Instrumentize Process Complete."
        print(msg)
        self.mflib_logger.info(msg)

        return all_data

    def get_switch_port_map(self, rack_prefixes=None):
        """
        Maps each dataplane interface in the slice to the FABRIC data-switch port and VLAN it uses,
        with a link to that sub-interface on the public-metrics Per Port Bandwidth dashboard.
        Read from the slice's FIM model; nothing is run on the nodes.

        Args:
            rack_prefixes (dict): Site -> rack prefix overrides for switch_ports.SITE_RACK_PREFIX.

        Returns:
            List of dict: One entry per interface. See switch_ports.get_switch_port_map.
        """
        return switch_ports.get_switch_port_map(self.slice, rack_prefixes)

    def add_switch_port_dashboard(self, rack_prefixes=None):
        """
        Writes the switch port map to the meas node at /home/mfuser/services/common/switch_ports.json
        and adds a Grafana dashboard (uid mflib-switch-ports) with a link per interface to
        public-metrics. Run after grafana_manager has been created; instrumentize does this.

        Args:
            rack_prefixes (dict): Site -> rack prefix overrides for switch_ports.SITE_RACK_PREFIX.

        Returns:
            dict: port_map and the grafana_manager update result.
        """
        msg = f"   Adding switch port dashboard..."
        print(msg)
        self.mflib_logger.info(msg)

        port_map = self.get_switch_port_map(rack_prefixes)
        for entry in port_map:
            if not entry["url"]:
                self.mflib_logger.warning(f"No public-metrics link for {entry}")

        port_map_filename = os.path.join(self.local_slice_directory, "switch_ports.json")
        with open(port_map_filename, "w") as f:
            json.dump(port_map, f, indent=2)
        self.meas_node.upload_file(port_map_filename, "/tmp/switch_ports.json")
        stdout, stderr = self.meas_node.execute(
            "sudo mkdir -p /home/mfuser/services/common;"
            "sudo mv /tmp/switch_ports.json /home/mfuser/services/common/switch_ports.json;"
            "sudo chown mfuser:mfuser /home/mfuser/services/common/switch_ports.json;",
            quiet=True,
        )
        if stderr:
            self.mflib_logger.error(f"STDERR: {stderr}")

        dashboard_filename = os.path.join(self.local_slice_directory, "switch_ports_dashboard.json")
        with open(dashboard_filename, "w") as f:
            json.dump(switch_ports.make_switch_port_dashboard(self.slice_name, port_map), f)
        commands = [
            {"cmd": "upload_dashboards", "dashboard_filenames": [dashboard_filename]},
            {"cmd": "add_dashboards", "dashboard_filenames": [dashboard_filename]},
        ]
        update_data = self.update("grafana_manager", data={"commands": commands}, files=[dashboard_filename])
        self.mflib_logger.debug(update_data)

        msg = f"   Adding switch port dashboard done."
        print(msg)
        self.mflib_logger.info(msg)
        return {"port_map": port_map, "grafana_manager": update_data}

    def _make_hosts_ini_file(self, set_ip=False):
        hosts = []
        mfuser = "mfuser"
        if set_ip:
            msg = f"Configuring Measurement Network..."
            print(msg)
            self.mflib_logger.info(msg)

        meas_node = self.slice.get_node(name=self.measurement_node_name)
        meas_site = meas_node.get_site()
        meas_network = self.slice.get_network(name=f"l3_meas_net_{meas_site}")
        meas_net_subnet = meas_network.get_subnet()
        networks = self.slice.get_networks()

        for network in networks:
            network_name = network.get_name()
            if network_name.startswith("l3_meas_net_"):
                network_site = network.get_site()
                interfaces = network.get_interfaces()
                for interface in interfaces:
                    this_node = interface.get_node()
                    ip_addr = interface.get_ip_addr()
                    if ip_addr in ("", None):
                        # Fablib has failed to configure this node
                        # Force configure
                        this_node.config()
                        ip_addr = interface.get_ip_addr()
                    # ansible_host must stay bare/unbracketed even for IPv6 --
                    # it's passed directly to SSH as the connection target,
                    # which does not accept bracket syntax. IPv6 bracketing
                    # belongs only where a "host:port" string actually gets
                    # built downstream (see slice_node_targets.yml.j2).
                    hosts.append(
                        f"{this_node.get_name()} "
                        f"ansible_host={ip_addr} "
                        f"hostname={this_node.get_name()} "
                        f"ansible_ssh_user={mfuser} "
                        f"node_exporter_listen_ip={ip_addr} "
                        f"ansible_ssh_common_args='-o StrictHostKeyChecking=no' "
                        f'management_ip_type="{this_node.validIPAddress(this_node.get_management_ip())}"'
                    )

        # Prometheus e_Elk
        hosts_txt = f"""
[all:vars]
ansible_ssh_private_key_file=/home/mfuser/.ssh/mfuser_private_key

"""
        # e_hosts_txt = ""
        hosts_tail = f"""

[elk:children]
Meas_Node

[workers:children]
Experiment_Nodes
"""

        experiment_nodes = "[Experiment_Nodes]\n"
        e_experiment_nodes = "[workers]\n"
        for host in hosts:
            if self.measurement_node_name in host:
                hosts_txt += "[Meas_Node]\n"
                hosts_txt += host + "\n\n"
            else:  # It is an experimenters node
                experiment_nodes += host + "\n"

        hosts_txt += experiment_nodes
        hosts_txt += hosts_tail
        hosts_ini = "hosts.ini"

        local_prom_hosts_filename = os.path.join(self.local_slice_directory, hosts_ini)

        with open(local_prom_hosts_filename, "w") as f:
            f.write(hosts_txt)

        remote_dir = "/tmp"
        # Upload the files to the meas node and move to correct locations
        self.meas_node.upload_file(
            local_prom_hosts_filename, f"{remote_dir}/{hosts_ini}"
        )
        msg = f"Measurement Network setup complete."
        print(msg)
        self.mflib_logger.info(msg)

        # create a common version of hosts.ini for all to access
        msg = f"Generating Ansible Inventory for Measurement Framework Deployment..."
        print(msg)
        self.mflib_logger.info(msg)

        stdout, stderr = self.meas_node.execute(
            f"sudo mkdir -p /home/mfuser/services/common;"
            f"sudo mv {remote_dir}/{hosts_ini} /home/mfuser/services/common/hosts.ini;"
            f"sudo chown -R mfuser:mfuser /home/mfuser/services /home/mfuser/mf_git;",
            quiet=True,
        )
        if stderr:
            print(f"STDERR: {stderr}")
            self.mflib_logger.error(f"STDERR: {stderr}")
        self.mflib_logger.debug(f"STDOUT: {stdout}")
        msg = f"Ansible Inventory for Measurement Framework Deployment generated and saved."
        print(msg)
        self.mflib_logger.info(msg)

    def download_common_hosts(self):
        """
        Downloads hosts.ini file and returns file text.
        Downloaded hosts.ini file will be stored locally for future reference.
        """
        try:
            local_file_path = self.common_hosts_file
            remote_file_path = os.path.join("/home/mfuser/services/common/hosts.ini")
            file_attributes = self.meas_node.download_file(
                local_file_path, remote_file_path, retry=1
            )  # , retry=3, retry_interval=10): # note retry is really tries

            with open(local_file_path) as f:
                hosts_text = f.read()
                return local_file_path, hosts_text

        except Exception as e:
            msg = f"downloading common hosts file Failed: {e}"
            print(msg)
            self.mflib_logger.error(msg)
            return "", ""

    def _set_all_hosts_file(self):
        meas_node_meas_net_ip = None
        for interface in self.meas_node.get_interfaces():
            if "meas-node-meas_nic" in interface.get_name():
                meas_node_meas_net_ip = interface.get_ip_addr()
        if meas_node_meas_net_ip:
            execute_threads = {}
            cmd = f'sudo echo -n "{meas_node_meas_net_ip} {self.measurement_node_name}\n" | sudo tee -a /etc/hosts; sudo echo -n "{meas_node_meas_net_ip} _meas_node\n" | sudo tee -a /etc/hosts;'
            for node in self.slice.get_nodes():
                execute_threads[node] = node.execute_thread(cmd)
            for node, thread in execute_threads.items():
                self.mflib_logger.info(
                    f"Waiting for result from node {node.get_name()}"
                )
                stdout, stderr = thread.result()
                if stdout:
                    self.mflib_logger.info(f"STDOUT: {stdout}")
                if stderr:
                    self.mflib_logger.error(f"STDERR: {stderr}")

    def _optimize_repos(self):
        nodes = self.slice.get_nodes()
        for node in nodes:
            IPv6Management = False
            ip_proto_index = "4"
            commands = "sudo ip -6 route del default via `ip -6 route show default|grep fe80|awk '{print $3}'` > /dev/null 2>&1"
            if node.validIPAddress(node.get_management_ip()) == "IPv6":
                IPv6Management = True
                ip_proto_index = "6"
            if [ele for ele in ["rocky", "centos"] if (ele in node.get_image())]:
                commands = (
                    f'sudo echo "max_parallel_downloads=10" |sudo tee -a /etc/dnf/dnf.conf;'
                    f'sudo echo "fastestmirror=True" |sudo tee -a /etc/dnf/dnf.conf;'
                    f'sudo echo "ip_resolve='
                    + ip_proto_index
                    + '" |sudo tee -a /etc/dnf/dnf.conf;'
                )
            elif [ele for ele in ["ubuntu", "debian"] if (ele in node.get_image())]:
                commands = (
                    'sudo echo "Acquire::ForceIPv'
                    + ip_proto_index
                    + ' "true";" | sudo tee -a /etc/apt/apt.conf.d/1000-force-ipv'
                    + ip_proto_index
                    + "-transport"
                )
            if commands:
                stdout, stderr = node.execute(commands, quiet=True)
                self.mflib_logger.info(f"STDOUT: {stdout}")
                if stderr:
                    self.mflib_logger.error(f"STDERR: {stderr}")

