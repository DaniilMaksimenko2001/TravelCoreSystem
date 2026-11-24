using System.Text;
using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class UserCreatePage : Page
    {
        public UserCreatePage()
        {
            InitializeComponent();
            Loaded += (_, _) => UsernameBox.Focus();
        }

        private async void Save_Click(object sender, RoutedEventArgs e)
        {
            ErrorText.Text = "";

            var password = PasswordBox.Password;
            var confirmPassword = ConfirmPasswordBox.Password;
            var role = (RoleBox.SelectedItem as ComboBoxItem)?.Tag?.ToString();
            var username = UsernameBox.Text.Trim();
            var name = NameBox.Text.Trim();
            var surname = SurnameBox.Text.Trim();
            var email = EmailBox.Text.Trim();

            if (username.Length == 0 || name.Length == 0 ||
                surname.Length == 0 || email.Length == 0 || role is null)
            {
                ErrorText.Text = "Заполните обязательные поля.";
                return;
            }
            if (password.EnumerateRunes().Count() < 8)
            {
                ErrorText.Text = "Пароль должен содержать не менее 8 символов.";
                return;
            }
            if (Encoding.UTF8.GetByteCount(password) > 72)
            {
                ErrorText.Text = "Пароль не должен превышать 72 байта UTF-8.";
                return;
            }
            if (password != confirmPassword)
            {
                ErrorText.Text = "Пароли не совпадают.";
                return;
            }

            var request = new UserCreateRequest
            {
                Username = username,
                Password = password,
                Name = name,
                Surname = surname,
                Patronym = string.IsNullOrWhiteSpace(PatronymBox.Text)
                    ? null
                    : PatronymBox.Text.Trim(),
                Email = email,
                Role = role
            };

            SaveButton.IsEnabled = CancelButton.IsEnabled = false;
            try
            {
                await UsersService.CreateAsync(request);
                GoBack();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                    ErrorText.Text = ApiErrors.Describe(ex);
            }
            finally
            {
                request.Password = "";
                PasswordBox.Clear();
                ConfirmPasswordBox.Clear();
                SaveButton.IsEnabled = CancelButton.IsEnabled = true;
            }
        }

        private void Cancel_Click(object sender, RoutedEventArgs e) => GoBack();

        private void GoBack()
        {
            if (NavigationService?.CanGoBack == true)
                NavigationService.GoBack();
            else
                NavigationService?.Navigate(new UsersPage());
        }
    }
}
