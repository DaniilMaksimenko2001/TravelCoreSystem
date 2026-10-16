using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class ClientEditPage : Page
    {
        private readonly ClientDto? _existing;

        public ClientEditPage(ClientDto? existing = null)
        {
            InitializeComponent();
            _existing = existing;

            if (existing is null)
            {
                HeaderText.Text = "Новый клиент";
            }
            else
            {
                HeaderText.Text = "Редактирование клиента";
                SurnameBox.Text = existing.Surname;
                NameBox.Text = existing.Name;
                EmailBox.Text = existing.Email;
                PhoneBox.Text = existing.Phone;
                PassportBox.Text = existing.Passport;
            }

            Loaded += (_, _) => SurnameBox.Focus();
        }

        private async void Save_Click(object sender, RoutedEventArgs e)
        {
            ErrorText.Text = "";

            var request = new ClientRequest
            {
                Surname = SurnameBox.Text.Trim(),
                Name = NameBox.Text.Trim(),
                Email = Optional(EmailBox.Text),
                Phone = Optional(PhoneBox.Text),
                Passport = Optional(PassportBox.Text)
            };

            if (request.Surname.Length == 0 || request.Name.Length == 0 || request.Passport is null)
            {
                ErrorText.Text = "Заполните обязательные поля: фамилия, имя, паспорт.";
                return;
            }

            SaveButton.IsEnabled = CancelButton.IsEnabled = false;
            try
            {
                if (_existing is null)
                    await ClientsService.CreateAsync(request);
                else
                    await ClientsService.UpdateAsync(_existing.Id, request);

                GoToList();
            }
            catch (Exception ex)
            {
                // при 401 пользователя уже вернули на экран входа
                if (!ApiErrors.IsUnauthorized(ex))
                    ErrorText.Text = ApiErrors.Describe(ex);

                SaveButton.IsEnabled = CancelButton.IsEnabled = true;
            }
        }

        private void Cancel_Click(object sender, RoutedEventArgs e) => GoToList();

        private void GoToList()
        {
            var nav = NavigationService;
            if (nav is null) return;   // страницу уже закрыли (например, вышли из системы)

            if (nav.CanGoBack) nav.GoBack();
            else nav.Navigate(new ClientsPage());
        }

        private static string? Optional(string? text)
        {
            var t = text?.Trim();
            return string.IsNullOrEmpty(t) ? null : t;
        }
    }
}