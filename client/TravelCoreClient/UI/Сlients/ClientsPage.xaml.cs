using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class ClientsPage : Page
    {
        private List<ClientDto> _all = new();
        private bool _busy;

        public ClientsPage()
        {
            InitializeComponent();
            Loaded += async (_, _) => await LoadAsync();
        }

        private ClientDto? Selected => ClientsGrid.SelectedItem as ClientDto;

        private async Task LoadAsync()
        {
            SetBusy(true);
            ErrorBanner.Visibility = Visibility.Collapsed;
            try
            {
                _all = await ClientsService.GetAllAsync();
                TotalCountText.Text = _all.Count.ToString();
                var month = DateTime.Now;
                NewCountText.Text = _all.Count(client =>
                    client.CreatedAt is DateTime createdAt &&
                    createdAt.Year == month.Year && createdAt.Month == month.Month).ToString();
                ApplyFilter();
            }
            catch (Exception ex)
            {
                if (!ApiErrors.IsUnauthorized(ex))
                {
                    _all = new();
                    TotalCountText.Text = "—";
                    NewCountText.Text = "—";
                    FilteredCountText.Text = "—";
                    ErrorText.Text = ApiErrors.Describe(ex);
                    ErrorBanner.Visibility = Visibility.Visible;
                    StatusText.Text = "Не удалось загрузить клиентов.";
                    ClientsGrid.ItemsSource = null;
                    EmptyState.Text = "Данные не загружены.";
                    EmptyState.Visibility = Visibility.Visible;
                }
            }
            finally
            {
                SetBusy(false);
            }
        }

        private void ApplyFilter()
        {
            var query = SearchBox.Text.Trim();
            IEnumerable<ClientDto> clients = _all;
            if (query.Length > 0)
            {
                clients = _all.Where(client =>
                    Contains(client.FullName, query) || Contains(client.Email, query) ||
                    Contains(client.Phone, query) || Contains(client.Passport, query));
            }

            var result = clients.ToList();
            ClientsGrid.ItemsSource = result;
            FilteredCountText.Text = result.Count.ToString();
            EmptyState.Text = query.Length == 0 ? "Клиентов пока нет." : "По вашему запросу ничего не найдено.";
            EmptyState.Visibility = result.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
            StatusText.Text = query.Length == 0
                ? $"Показано клиентов: {result.Count}"
                : $"Найдено: {result.Count} из {_all.Count}";
            UpdateButtons();
        }

        private static bool Contains(string? value, string query) =>
            value?.Contains(query, StringComparison.CurrentCultureIgnoreCase) == true;

        private void SetBusy(bool busy)
        {
            _busy = busy;
            Progress.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            AddButton.IsEnabled = RefreshButton.IsEnabled = !busy;
            SearchBox.IsEnabled = !busy;
            UpdateButtons();
        }

        private void UpdateButtons()
        {
            EditButton.IsEnabled = DeleteButton.IsEnabled = !_busy && Selected is not null;
        }

        private void ShowError(Exception ex)
        {
            if (ApiErrors.IsUnauthorized(ex)) return;
            ErrorText.Text = ApiErrors.Describe(ex);
            ErrorBanner.Visibility = Visibility.Visible;
        }

        private void ClientsGrid_SelectionChanged(object sender, SelectionChangedEventArgs e) =>
            UpdateButtons();

        private void SearchBox_TextChanged(object sender, TextChangedEventArgs e)
        {
            if (ClientsGrid is not null) ApplyFilter();
        }

        private async void Refresh_Click(object sender, RoutedEventArgs e) => await LoadAsync();

        private void Add_Click(object sender, RoutedEventArgs e) =>
            NavigationService?.Navigate(new ClientEditPage());

        private void Edit_Click(object sender, RoutedEventArgs e) => EditSelected();

        private void ClientsGrid_DoubleClick(object sender, MouseButtonEventArgs e) => EditSelected();

        private void EditSelected()
        {
            if (Selected is { } client)
                NavigationService?.Navigate(new ClientEditPage(client));
        }

        private async void Delete_Click(object sender, RoutedEventArgs e)
        {
            if (Selected is not { } client) return;

            var answer = MessageBox.Show(
                $"Удалить клиента {client.FullName}?", "Подтверждение",
                MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes) return;

            SetBusy(true);
            try
            {
                await ClientsService.DeleteAsync(client.Id);
                await LoadAsync();
            }
            catch (Exception ex)
            {
                ShowError(ex);
                SetBusy(false);
            }
        }
    }
}
