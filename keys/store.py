import subprocess

from .config import service


def _quote_interactive(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r") + '"'


class Store:
    def __init__(self, runner=None, service_name=None):
        self.runner = runner or subprocess.run
        self.service = service_name or service()

    def set_value(self, name, value):
        command = "add-generic-password -U -s %s -a %s -w %s\n" % (
            _quote_interactive(self.service), _quote_interactive(name), _quote_interactive(value))
        result = self.runner(["/usr/bin/security", "-i"], input=command, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if result.returncode:
            # Interactive security diagnostics may echo their input command.
            raise RuntimeError("security -i failed while storing %s" % name)

    def get_value(self, name):
        result = self.runner(["/usr/bin/security", "find-generic-password", "-s", self.service,
                              "-a", name, "-w"], text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
        if result.returncode:
            return None
        return result.stdout[:-1] if result.stdout.endswith("\n") else result.stdout

    def has_value(self, name):
        result = self.runner(["/usr/bin/security", "find-generic-password", "-s", self.service,
                              "-a", name], text=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        return result.returncode == 0

    def delete_value(self, name):
        result = self.runner(["/usr/bin/security", "delete-generic-password", "-s", self.service,
                              "-a", name], text=True, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        return result.returncode == 0
