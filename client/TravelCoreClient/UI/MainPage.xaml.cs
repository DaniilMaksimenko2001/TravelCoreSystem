using System.Windows;
using System.Windows.Controls;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class MainPage : Page
    {
        private bool _isBusy;

        public MainPage()
        {
            InitializeComponent();
            GreetingText.Text = $"Добрый день, {Session.Username ?? "пользователь"}";
            RoleText.Text = Session.RoleDisplayName;
            Loaded += async (_, _) => await LoadAsync();
        }

        private async Task LoadAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                var clientsTask = ClientsService.GetAllAsync();
                var countriesTask = CountriesService.GetPageAsync(size: 1);
                await Task.WhenAll(clientsTask, countriesTask);

                var clients = await clientsTask;
                var countries = await countriesTask;
                var month = DateTime.Now;
                ClientCountText.Text = clients.Count.ToString();
                NewClientCountText.Text = clients.Count(client =>
                    client.CreatedAt is DateTime createdAt &&
                    createdAt.Year == month.Year && createdAt.Month == month.Month).ToString();
                CountryCountText.Text = countries.Total.ToString();

                var recentClients = clients
                    .OrderByDescending(client => client.CreatedAt ?? DateTime.MinValue)
                    .Take(8)
                    .ToList();
                ClientsGrid.ItemsSource = recentClients;
                EmptyState.Visibility = recentClients.Count == 0
                    ? Visibility.Visible : Visibility.Collapsed;
                StatusText.Text = $"Показано последних клиентов: {recentClients.Count}";
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = "Не удалось обновить сводку.";
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void SetBusy(bool busy)
        {
            _isBusy = busy;
            RefreshButton.IsEnabled = !busy;
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e)
        {
            if (!_isBusy) await LoadAsync();
        }

        private void OpenBookings_Click(object sender, RoutedEventArgs e) =>
            NavigationService?.Navigate(new UnavailableSectionPage(
                "Бронирования", "Все брони, статусы и суммы", showBookingSteps: true));
    }
}
