"""Local, non-networked privacy information for the desktop."""

DESKTOP_PRIVACY_NOTICE = (
    "KanakkuPillai stores shop records in the configured local database. "
    "Records can include customer, supplier, employee and financial information. "
    "Backups and exports may also contain sensitive business data.\n\n"
    "Authorized shop services can exchange business information with paired devices. "
    "Exports and sharing send information to the destination you choose. "
    "Use the shop's access controls and protect the computer and backup locations.\n\n"
    "Contact your shop administrator for access, device revocation, retention "
    "and deletion requests. The publisher must provide a complete privacy policy "
    "before public release."
)


def show_desktop_privacy(parent):
    from tkinter import messagebox
    messagebox.showinfo("KanakkuPillai privacy information", DESKTOP_PRIVACY_NOTICE,
                        parent=parent)
