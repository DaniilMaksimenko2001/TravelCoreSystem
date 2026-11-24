using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class UsersPage : Page
    {
        public UsersPage()
        {
            InitializeComponent();
            AddButton.Visibility = Session.IsInRole("admin")
                ? Visibility.Visible
                : Visibility.Collapsed;
            Loaded += async (_, _) => await LoadAsync();
        }

        private async Task LoadAsync()
        {
            Progress.Visibility = Visibility.Visible;
            RefreshButton.IsEnabled = false;
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var users = await UsersService.GetAllAsync();
                UsersGrid.ItemsSource = users;
                EmptyState.Visibility = users.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
                StatusText.Text = $"Показано пользователей: {users.Count}";
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    UsersGrid.ItemsSource = null;
                    EmptyState.Visibility = Visibility.Visible;
                    EmptyState.Text = "Данные не загружены.";
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = "Не удалось загрузить пользователей.";
                }
            }
            finally
            {
                Progress.Visibility = Visibility.Collapsed;
                RefreshButton.IsEnabled = true;
            }
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e) => await LoadAsync();

        private void Add_Click(object sender, RoutedEventArgs e) =>
            NavigationService?.Navigate(new UserCreatePage());
    }
}
