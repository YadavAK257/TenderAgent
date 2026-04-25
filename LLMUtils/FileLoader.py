import os

class TenderFileLoader:

    @staticmethod
    def load_files(folder_path, extensions=(".pdf", ".xls", ".xlsx")):
        """
        Automatically loads all tender files from a folder.
        """
        file_paths = []

        for root, dirs, files in os.walk(folder_path):
            for file in files:
                if file.lower().endswith(extensions):
                    file_paths.append(os.path.join(root, file))

        return file_paths